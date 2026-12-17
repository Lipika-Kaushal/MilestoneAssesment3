"""Load the knowledge base into Azure AI Search (chunks + embeddings + citations).

    python -m agents.rag.ingest            # needs SEARCH_ENDPOINT, AOAI_ENDPOINT, EMBED_DEPLOYMENT
"""
from __future__ import annotations

import hashlib

from common.config import env

from . import load_chunks


def main() -> None:  # pragma: no cover - requires Azure
    from azure.identity import DefaultAzureCredential
    from azure.search.documents import SearchClient
    from azure.search.documents.indexes import SearchIndexClient
    from azure.search.documents.indexes.models import (HnswAlgorithmConfiguration, SearchableField, SearchField,
                                                       SearchFieldDataType, SearchIndex, SimpleField, VectorSearch,
                                                       VectorSearchProfile)

    from agents.core.llm import _client

    cred = DefaultAzureCredential(managed_identity_client_id=env("AZURE_CLIENT_ID"))
    name = env("SEARCH_INDEX", "hospital-kb")
    fields = [SimpleField(name="id", type=SearchFieldDataType.String, key=True),
              SimpleField(name="doc_id", type=SearchFieldDataType.String, filterable=True),
              SearchableField(name="title", type=SearchFieldDataType.String),
              SearchableField(name="section", type=SearchFieldDataType.String),
              SimpleField(name="citation", type=SearchFieldDataType.String),
              SimpleField(name="source", type=SearchFieldDataType.String),
              SearchableField(name="text", type=SearchFieldDataType.String),
              SearchField(name="vector", type=SearchFieldDataType.Collection(SearchFieldDataType.Single),
                          searchable=True, vector_search_dimensions=1536, vector_search_profile_name="p")]
    SearchIndexClient(env("SEARCH_ENDPOINT"), cred).create_or_update_index(SearchIndex(
        name=name, fields=fields, vector_search=VectorSearch(
            algorithms=[HnswAlgorithmConfiguration(name="h")], profiles=[VectorSearchProfile(name="p", algorithm_configuration_name="h")])))
    docs = []
    for c in load_chunks():
        emb = _client().embeddings.create(model=env("EMBED_DEPLOYMENT"), input=c["section"] + "\n" + c["text"])
        docs.append(c | {"id": hashlib.sha1(c["citation"].encode()).hexdigest(), "vector": emb.data[0].embedding})
    SearchClient(env("SEARCH_ENDPOINT"), name, cred).upload_documents(docs)
    print(f"Uploaded {len(docs)} chunks to {name}")


if __name__ == "__main__":
    main()
