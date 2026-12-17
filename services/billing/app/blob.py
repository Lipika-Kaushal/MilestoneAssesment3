"""Invoice PDFs in Azure Blob Storage (BIL-1), using the app's managed identity.

INVOICE_BLOB_CONTAINER_URL=https://<account>.blob.core.windows.net/invoices enables it;
without it (local runs) PDFs stay on the local disk.
"""
from __future__ import annotations

import httpx

from common.config import env
from common.logging import log_event

_VERSION = "2023-11-03"
_cred = None


def container_url() -> str | None:
    return (env("INVOICE_BLOB_CONTAINER_URL") or "").rstrip("/") or None


def _headers() -> dict:
    global _cred
    if _cred is None:
        from azure.identity import DefaultAzureCredential
        _cred = DefaultAzureCredential(exclude_interactive_browser_credential=True)
    token = _cred.get_token("https://storage.azure.com/.default").token
    return {"Authorization": f"Bearer {token}", "x-ms-version": _VERSION}


def upload(name: str, data: bytes) -> str | None:
    """Upload and return the blob URL, or None if Blob is not configured or fails (local copy kept)."""
    base = container_url()
    if not base:
        return None
    url = f"{base}/{name}"
    try:
        r = httpx.put(url, content=data, timeout=10, headers=_headers() | {
            "x-ms-blob-type": "BlockBlob", "Content-Type": "application/pdf"})
        r.raise_for_status()
        log_event("invoice.pdf_stored", store="blob", status=r.status_code)
        return url
    except Exception as exc:  # noqa: BLE001 - keep the invoice; the local PDF is the fallback
        log_event("invoice.pdf_blob_failed", level="WARNING", error_code="DEP_UNAVAILABLE",
                  exception=type(exc).__name__)
        return None


def download(url: str) -> bytes:
    r = httpx.get(url, timeout=10, headers=_headers())
    r.raise_for_status()
    return r.content
