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


for name in ("invoice_archive", "invoices"):
    spec = importlib.util.spec_from_file_location(f"mytim.{name}", ROOT / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[f"mytim.{name}"] = module
    spec.loader.exec_module(module)
invoices = sys.modules["mytim.invoices"]

LINE_FIXED = "0423000000"
LINE_MOBILE = "3310000000"


async def _serve_api(routes):
    app = web.Application()
    for method, path, handler in routes:
        app.router.add_route(method, path, handler)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    api.API_BASE = f"http://127.0.0.1:{port}/api"
    return runner


def test_parsers():
    assert api.it_date("05/11/26") == "2026-11-05"
    assert api.it_date("05/11/2026") == "2026-11-05"
    assert api.it_date("bad") is None
    assert api.it_number("1.234,56") == 1234.56
    assert api.it_number("9,99 €") == 9.99
    assert api.it_number("") is None
    assert api.parse_invoice({}) is None
    assert api.masked(LINE_FIXED) == "…000"


def test_account_calls():
    seen = {}

    async def scenario():
        async def consistenze(request):
            seen["auth"] = request.headers["Authorization"]
            seen["channel"] = request.headers["Channel"]
            return web.json_response({"status": "OK", "sim": [
                {"type": "Fisso", "msisdn": LINE_FIXED, "prefix": "0423", "stato": "ATTIVA"},
                {"type": "PP", "msisdn": LINE_MOBILE, "prefix": "331", "stato": "ATTIVA"}]})

        async def fatture(request):
            assert request.match_info["line"] == LINE_FIXED
            return web.json_response({"status": "OK", "numeroFattureDaPagare": 0, "fattura": [
                {"numeroFattura": "RA00000001", "annoEmissione": "2026", "meseEmissione": "10",
                 "dataEmissione": "05/10/26", "dataScadenza": "05/11/26", "importoFattura": "30,90",
                 "statoPagamento": "domiciliata", "downloadPDF": True},
                {"numeroFattura": "RA00000002", "annoEmissione": "2026", "meseEmissione": "11",
                 "dataEmissione": "05/11/26", "dataScadenza": "05/12/26", "importoFattura": "31,90",
                 "statoPagamento": "domiciliata", "downloadPDF": True}]})

        async def pdf(request):
            seen["pdf_body"] = await request.json()
            seen["pdf_ctype"] = request.headers["Content-Type"]
            return web.Response(body=b"%PDF-1.7 test", content_type="application/pdf")

        async def credito(request):
            return web.json_response({"status": "OK", "credito": "12,34", "bonus1": "0,00",
                                      "dataUltimoAggiornamento": "2026-12-05T10:00:00"})

        runner = await _serve_api([
            ("GET", "/api/v6/consistenze", consistenze),
            ("GET", "/api/fatture/v2/{line}/LST", fatture),
            ("POST", "/api/downloadFatturaPDF/{line}", pdf),
            ("GET", "/api/credito/{line}", credito),
        ])
        try:
            async with aiohttp.ClientSession() as session:
                client = api.MyTimApi(session, "at-1")
                lines = await client.lines()
                inv = await client.invoices(LINE_FIXED)
                body = await client.invoice_pdf(LINE_FIXED, inv["invoices"][0])
                credit = await client.credit(LINE_MOBILE)
        finally:
            await runner.cleanup()
        return lines, inv, body, credit

    lines, inv, body, credit = run(scenario())
    assert [(line.kind, line.number) for line in lines] == [("fixed", LINE_FIXED), ("mobile", LINE_MOBILE)]
    assert seen["auth"] == "Bearer at-1" and seen["channel"] == "MYTIMWEB"
    assert inv["invoices"][0]["numero"] == "RA00000002"  # newest first
    assert inv["invoices"][0]["importo"] == 31.9 and inv["invoices"][0]["scadenza"] == "2026-12-05"
    assert seen["pdf_body"] == {"anno": "2026", "mese": "11", "numeroFattura": "RA00000002"}
    assert seen["pdf_ctype"].startswith("application/json")
    assert body.startswith(b"%PDF-")
    assert credit == {"credit": 12.34, "bonus": 0.0, "updated": "2026-12-05T10:00:00"}


def test_api_auth_error_hides_line():
    async def scenario():
        async def refused(request):
            return web.json_response({"errorCode": "AUTH01"}, status=401)
        runner = await _serve_api([("GET", "/api/credito/{line}", refused)])
        try:
            async with aiohttp.ClientSession() as session:
                with pytest.raises(api.MyTimApiAuthError) as caught:
                    await api.MyTimApi(session, "at-1").credit(LINE_MOBILE)
        finally:
            await runner.cleanup()
        assert LINE_MOBILE not in str(caught.value)
    run(scenario())


def test_archive_no_overwrite(tmp_path):
    ref = invoices.InvoiceRef(LINE_FIXED, {"numero": "RE0001", "anno": "2026"})
    assert ref.relative == "2026/RE0001.pdf"
    dated = invoices.InvoiceRef(LINE_FIXED, {"numero": "RE0002", "anno": "2026", "emissione": "2026-11-16"})
    assert dated.relative == "2026/2026-11-16-bolletta-tim-re0002.pdf"
    path = invoices.resolve(tmp_path, None, ref.relative)
    assert invoices.store_pdf(path, b"%PDF-first") is True
    assert invoices.store_pdf(path, b"%PDF-second") is False
    assert path.read_bytes() == b"%PDF-first"
    assert not list(path.parent.glob("*.part"))
    with pytest.raises(invoices.InvoiceError):
        invoices.store_pdf(tmp_path / "x.pdf", b"<html>")
    with pytest.raises(invoices.InvoiceError):
        invoices.resolve(tmp_path, None, "../escape.pdf")


def test_nas_archive_marker(tmp_path, monkeypatch):
    share = tmp_path / "share"
    root = share / "HABolletteTIM"
    root.mkdir(parents=True)
    (root / ".ha-invoice-archive").write_text("mytim\n")
    config = tmp_path / "archivio_bollette.json"
    config.write_text('{"mytim": {"root": "%s"}}' % root)
    monkeypatch.setattr(sys.modules["mytim.invoice_archive"], "_SHARE", share)
    archive = sys.modules["mytim.invoice_archive"].load_invoice_archive(config, "mytim")
    assert archive.root == root.resolve()
    assert invoices.resolve(root, archive, "2026/RE0001.pdf") == root.resolve() / "2026/RE0001.pdf"
    (root / ".ha-invoice-archive").write_text("ats")
    with pytest.raises(invoices.InvoiceError):
        invoices.resolve(root, archive, "2026/RE0001.pdf")
