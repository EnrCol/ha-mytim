"""Offline tests of the token client: rotation, refused tokens, no secret in errors.

Run: python3 -m pytest tests  (needs aiohttp and pytest; Home Assistant is not required)
"""
import asyncio
import importlib.util
import sys
import types
from pathlib import Path

import aiohttp
import pytest
from aiohttp import web

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "mytim"
package = types.ModuleType("mytim")
package.__path__ = [str(ROOT)]
sys.modules["mytim"] = package
for name in ("const", "api"):
    spec = importlib.util.spec_from_file_location(f"mytim.{name}", ROOT / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[f"mytim.{name}"] = module
    spec.loader.exec_module(module)
api = sys.modules["mytim.api"]

SECRET = "rt-secret-0000-1111-2222-333333333333"


async def _serve(handler):
    app = web.Application()
    app.router.add_post("/token", handler)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    api.TOKEN_URL = f"http://127.0.0.1:{port}/token"
    return runner


def run(coro):
    return asyncio.run(coro)


def test_rotation():
    async def scenario():
        async def handler(request):
            form = await request.post()
            assert form["grant_type"] == "refresh_token"
            assert form["client_id"] == "017da076-4447-4b82-89df-10cf1c15471a"
            return web.json_response({"access_token": "a2", "refresh_token": "r2", "expires_in": 28800,
                                      "token_type": "Bearer", "scope": "openid oob"})
        runner = await _serve(handler)
        try:
            async with aiohttp.ClientSession() as session:
                tokens = await api.refresh(session, "r1")
        finally:
            await runner.cleanup()
        assert (tokens.access_token, tokens.refresh_token) == ("a2", "r2")
    run(scenario())


@pytest.mark.parametrize("status,error", [(400, api.MyTimAuthError), (401, api.MyTimAuthError),
                                          (500, api.MyTimError), (200, api.MyTimError)])
def test_errors_hide_tokens(status, error):
    async def scenario():
        async def handler(request):
            body = {"error": "invalid_grant", "echo": SECRET} if status != 200 else {"echo": SECRET}
            return web.json_response(body, status=status)
        runner = await _serve(handler)
        try:
            async with aiohttp.ClientSession() as session:
                with pytest.raises(error) as caught:
                    await api.refresh(session, SECRET)
        finally:
            await runner.cleanup()
        assert SECRET not in str(caught.value)
        assert caught.value.__cause__ is None
    run(scenario())
