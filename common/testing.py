"""In-process platform for tests and local demos: every service app runs in a
TestClient, outbound HTTP is routed by port to the right app, and events flow
through the in-memory bus. pump() drives outbox relays and consumers until the
platform is quiet, so end-to-end scenarios are deterministic."""
from __future__ import annotations

import anyio
import httpx
from fastapi.testclient import TestClient

from .config import SERVICE_PORTS
from .http import _TRANSPORT, set_transport


class RoutingTransport(httpx.BaseTransport):
    def __init__(self, platform: "LocalPlatform"):
        self.platform = platform

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        name = self.platform.by_port.get(request.url.port)
        if name is None or name in self.platform.down:
            raise httpx.ConnectError(f"no service on port {request.url.port}", request=request)
        response = self.platform.clients[name]._transport.handle_request(request)
        return httpx.Response(response.status_code, headers=response.headers, content=response.read())


class AsyncRoutingTransport(httpx.AsyncBaseTransport):
    def __init__(self, sync: RoutingTransport):
        self.sync = sync

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        await request.aread()
        response = await anyio.to_thread.run_sync(self.sync.handle_request, request)
        return httpx.Response(response.status_code, headers=response.headers, content=response.read())


class LocalPlatform:
    def __init__(self, apps: dict):
        self.apps = apps
        self.clients: dict[str, TestClient] = {}
        self.by_port = {SERVICE_PORTS[name]: name for name in apps}
        self.down: set[str] = set()

    def __enter__(self):
        for name, app in self.apps.items():
            client = TestClient(app, raise_server_exceptions=False)
            client.__enter__()
            self.clients[name] = client
        sync = RoutingTransport(self)
        set_transport(sync)
        _TRANSPORT["async_transport"] = AsyncRoutingTransport(sync)
        return self

    def __exit__(self, *exc):
        for client in self.clients.values():
            client.__exit__(None, None, None)
        set_transport(None)
        _TRANSPORT.pop("async_transport", None)

    def pump(self, rounds: int = 30) -> int:
        """Run relays, consumers and periodic jobs until nothing is left to do."""
        total = 0
        for _ in range(rounds):
            work = 0
            for name, app in self.apps.items():
                if name in self.down:
                    continue
                worker = getattr(app.state, "worker", None)
                if worker is not None:
                    work += worker.run_once()
            total += work
            if work == 0:
                break
        return total

    def stop(self, name: str) -> None:
        self.down.add(name)

    def start(self, name: str) -> None:
        self.down.discard(name)
