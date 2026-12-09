"""Browser hand-off smoke test against the actual Home Assistant flow manager.

Run inside a Home Assistant Core container with this checkout as the working directory:
    python tests/test_pairing.py
The TIM refresh and account calls are mocked. No customer session is used.
"""
from __future__ import annotations

import asyncio
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlsplit

import aiohttp
try:
    from homeassistant import bootstrap
except ModuleNotFoundError:
    if __name__ == "__main__":
        raise
    import pytest
    pytest.skip("Home Assistant Core is required for the pairing smoke test", allow_module_level=True)
from homeassistant.runner import RuntimeConfig
from homeassistant.data_entry_flow import FlowResultType


async def run_flow(config: str) -> None:
    component = Path(__file__).resolve().parents[1] / "custom_components" / "mytim"
    shutil.copytree(component, Path(config) / "custom_components" / "mytim")
    host = "127.0.0.1"
    (Path(config) / "configuration.yaml").write_text(
        f"homeassistant:\n  internal_url: http://{host}:8125\n"
        f"http:\n  server_host: {host}\n  server_port: 8125\n"
        "persistent_notification:\nconfig:\n"
    )
    hass = await bootstrap.async_setup_hass(RuntimeConfig(config_dir=config, skip_pip=True))
    assert hass is not None
    await hass.async_start()
    try:
        async with aiohttp.ClientSession() as client:
            await verify_flow(hass, client, f"http://{host}:8125")
    finally:
        await hass.async_stop()


async def verify_flow(hass, client, origin: str) -> None:
    # Once the integration is set up, a saved bookmark must work even before a new pairing flow.
    from custom_components.mytim import pairing as pair_module
    assert await bootstrap.async_setup_component(hass, "mytim", {})
    async with client.get(origin + pair_module.RECEIVE_PATH) as response:
        assert response.status == 200
        assert "Nessuna sessione ricevuta" in await response.text()
    manager = hass.config_entries.flow
    result = await manager.async_init("mytim", context={"source": "user"})
    assert result["type"] is FlowResultType.MENU, result["type"]
    flow = result["flow_id"]
    step = await manager.async_configure(flow, {"next_step_id": "browser"})
    assert step["type"] is FlowResultType.EXTERNAL_STEP, step
    query = {key: values[0] for key, values in parse_qs(urlsplit(step["url"]).query).items()}
    async with client.get(step["url"]) as response:
        assert response.status == 200
        page = await response.text()
        assert "MyTIM → HA" in page and "api/mytim/pair/start" in page
        assert "credentials: 'same-origin'" in page
        assert "redirect: 'error'" in page
        assert "credentials: 'omit'" not in page
    from custom_components.mytim import config_flow, coordinator, pairing
    from custom_components.mytim.const import REAUTH_NOTIFICATION
    from homeassistant.components import persistent_notification
    pending = hass.data[pairing.DATA_KEY]
    pair = pending.get(flow, query["state"])
    assert pair is not None and len(pair.code) == 8
    api = origin + pairing.RECEIVE_PATH
    async with client.get(api) as response:
        assert response.status == 200
        page = await response.text()
        assert "credentials: 'same-origin'" in page
        assert "redirect: 'error'" in page
        assert "credentials: 'omit'" not in page
    headers = {"Origin": origin}
    payload = {**query, "token": "test-session"}
    fake_pair = AsyncMock(return_value=None)
    with patch.object(config_flow.MyTimConfigFlow, "_pair", fake_pair):
        async with client.post(api, headers={"Origin": "https://example.invalid"}, json=payload) as response:
            assert response.status == 403
        async with client.post(api, headers=headers, json={**payload, "state": "x" * 43}) as response:
            assert response.status == 410
        async with client.post(api, headers=headers, json=payload) as response:
            assert response.status == 200
        fake_pair.assert_awaited_once_with("test-session")
        async with client.post(api, headers=headers, json=payload) as response:
            assert response.status == 410
        async with client.post(origin + pairing.STATUS_PATH, headers=headers, json=query) as response:
            assert response.status == 200
    # Finish the flow without loading a real account or using the mock session.
    with (patch("custom_components.mytim.async_setup_entry", AsyncMock(return_value=True)),
          patch("custom_components.mytim.async_unload_entry", AsyncMock(return_value=True))):
        done = await manager.async_configure(flow)
        assert done["type"] is FlowResultType.CREATE_ENTRY, done["type"]
        entry = done["result"]
        assert entry.data == {}
        await hass.async_block_till_done()
        coordinator.MyTimCoordinator(hass, entry)._notify_reauth()
        assert REAUTH_NOTIFICATION in persistent_notification._async_get_or_create_notifications(hass)
        await verify_reauth(hass, client, api, headers, entry, config_flow, pairing)
        assert REAUTH_NOTIFICATION not in persistent_notification._async_get_or_create_notifications(hass)
    print("Pairing HTTP: same-browser success, foreign origin rejected, bad state rejected, replay rejected.")


async def verify_reauth(hass, client, api, headers, entry, config_flow, pairing) -> None:
    manager = hass.config_entries.flow
    menu = await manager.async_init("mytim", context={"source": "reauth", "entry_id": entry.entry_id}, data={})
    flow = menu["flow_id"]
    assert menu["type"] is FlowResultType.MENU
    step = await manager.async_configure(flow, {"next_step_id": "reconnect"})
    assert step["type"] is FlowResultType.EXTERNAL_STEP
    state = parse_qs(urlsplit(step["url"]).query)["state"][0]
    pending = hass.data[pairing.DATA_KEY]
    pair = pending.get(flow, state)
    assert pair is not None
    fake_pair = AsyncMock(return_value=None)
    with patch.object(config_flow.MyTimConfigFlow, "_pair", fake_pair):
        async with client.post(api, headers=headers, json={"code": "AAAAAAAA", "token": "test-reauth"}) as response:
            assert response.status == 403
        code = f"{pair.code[:4]}-{pair.code[4:]}".lower()
        async with client.post(api, headers=headers, json={"code": code, "token": "test-reauth"}) as response:
            assert response.status == 200
        async with client.post(api, headers=headers, json={"code": code, "token": "test-reauth"}) as response:
            assert response.status == 403
        fake_pair.assert_awaited_once_with("test-reauth")
        done = await manager.async_configure(flow)
        assert done["type"] is FlowResultType.ABORT and done["reason"] == "reauth_successful", done
    pending.issue("expired")
    original_clock = pairing.monotonic
    with patch.object(pairing, "monotonic", lambda: original_clock() + pairing.TTL + 1):
        code = pending._states["expired"].code
        assert pending.consume_code(code)[1] is None
        for _ in range(pairing.MAX_CODE_FAILURES):
            pending.consume_code("AAAAAAAA")
        assert pending.consume_code(code)[2] == 429
    menu = await manager.async_init("mytim", context={"source": "reauth", "entry_id": entry.entry_id}, data={})
    manual = await manager.async_configure(menu["flow_id"], {"next_step_id": "reauth_manual"})
    assert manual["type"] is FlowResultType.FORM
    with patch.object(config_flow.MyTimConfigFlow, "_pair", AsyncMock(return_value="invalid_token")):
        rejected = await manager.async_configure(menu["flow_id"], {"refresh_token": "wrong"})
        assert rejected["errors"] == {"base": "invalid_token"}
    print("Reauth: pairing code is one-time, expires and is rate limited; manual fallback returns validation errors.")


if __name__ == "__main__":
    with TemporaryDirectory(prefix="mytim-pairing-test-") as config:
        asyncio.run(run_flow(config))
