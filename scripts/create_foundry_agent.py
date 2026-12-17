"""Create (once) the Billing explanation agent in Foundry Agent Service and print its id.

    python scripts/create_foundry_agent.py https://<account>.services.ai.azure.com/api/projects/<project> gpt-5-nano
Then set FOUNDRY_PROJECT_ENDPOINT and FOUNDRY_AGENT_ID on the agents container app.
"""
import sys
from pathlib import Path

import httpx
from azure.identity import DefaultAzureCredential

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agents.foundry import API, INSTRUCTIONS  # noqa: E402

endpoint, model = sys.argv[1].rstrip("/"), sys.argv[2]
token = DefaultAzureCredential().get_token("https://ai.azure.com/.default").token
r = httpx.post(f"{endpoint}/assistants", params={"api-version": API}, timeout=30,
               headers={"Authorization": f"Bearer {token}"},
               json={"model": model, "name": "lipika-billing-explainer", "instructions": INSTRUCTIONS})
r.raise_for_status()
print(r.json()["id"])
