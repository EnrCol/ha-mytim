"""One-time browser pairing for MyTIM setup and reauthentication."""
from __future__ import annotations

from dataclasses import dataclass
from hmac import compare_digest
import json
from pathlib import Path
import re
from secrets import choice, token_urlsafe
from time import monotonic
from urllib.parse import urlsplit

from aiohttp import web
from homeassistant.components.http import HomeAssistantView, KEY_HASS
from homeassistant.core import HomeAssistant, callback
from homeassistant.data_entry_flow import UnknownFlow
from homeassistant.helpers.network import NoURLAvailableError, get_url, is_cloud_connection

from .const import CONF_REFRESH_TOKEN, DOMAIN

START_PATH = "/api/mytim/pair/start"
RECEIVE_PATH = "/api/mytim/pair/receive"
STATUS_PATH = "/api/mytim/pair/status"
TIM_ORIGIN = "https://mytim.tim.it"
TTL = 600
MAX_BODY = 8192
CODE_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
CODE_RE = re.compile(f"[{CODE_ALPHABET}]{{8}}")
MAX_CODE_FAILURES = 8
CODE_FAILURE_WINDOW = 300
STATE_RE = re.compile(r"[A-Za-z0-9_-]{43}")
FLOW_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")
TOKEN_RE = re.compile(r"[\x21-\x7e]{1,4096}")
DATA_KEY = f"{DOMAIN}_browser_pairing"
STORAGE_KEY = "mytim.browser_pairing"
SOURCE = Path(__file__).with_name("bookmarklet.js")
HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


@dataclass
class Pairing:
    state: str
    code: str
    expires: float
    used: bool = False
    complete: bool = False


class Pending:
    def __init__(self) -> None:
        self._states: dict[str, Pairing] = {}
        self._failures: list[float] = []

    def issue(self, flow: str) -> str:
        now = monotonic()
        self._states = {key: pair for key, pair in self._states.items() if pair.expires > now}
        codes = {pair.code for pair in self._states.values()}
        code = "".join(choice(CODE_ALPHABET) for _ in range(8))
        while code in codes:
            code = "".join(choice(CODE_ALPHABET) for _ in range(8))
        state = token_urlsafe(32)
        self._states[flow] = Pairing(state, code, now + TTL)
        return state

    def get(self, flow: str, state: str) -> Pairing | None:
        pair = self._states.get(flow)
        if pair and pair.expires > monotonic() and STATE_RE.fullmatch(state) and compare_digest(pair.state, state):
            return pair
        return None

    def consume(self, flow: str, state: str) -> Pairing | None:
        pair = self.get(flow, state)
        if not pair or pair.used:
            return None
        pair.used = True
        return pair

    def consume_code(self, code: str) -> tuple[str | None, Pairing | None, int]:
        now = monotonic()
        self._failures = [when for when in self._failures if now - when < CODE_FAILURE_WINDOW]
        if len(self._failures) >= MAX_CODE_FAILURES:
            return None, None, 429
        normalized = re.sub(r"[\s-]", "", code).upper()
        if CODE_RE.fullmatch(normalized):
            for flow, pair in self._states.items():
                if pair.expires > now and not pair.used and compare_digest(pair.code, normalized):
                    pair.used = True
                    return flow, pair, 200
        self._failures.append(now)
        return None, None, 403

    def discard_incomplete(self, flow: str) -> None:
        pair = self._states.get(flow)
        if pair and not pair.complete:
            self._states.pop(flow, None)


@callback
def register(hass: HomeAssistant) -> Pending:
    if DATA_KEY not in hass.data:
        hass.data[DATA_KEY] = Pending()
        hass.http.register_view(StartView)
        hass.http.register_view(ReceiveView)
        hass.http.register_view(StatusView)
    return hass.data[DATA_KEY]


def _page(body: str, script: str = "", *, status: int = 200) -> web.Response:
    nonce = token_urlsafe(24)
    csp = (f"default-src 'none'; script-src 'nonce-{nonce}'; connect-src 'self'; "
           "style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
    return web.Response(
        text=("<!doctype html><html lang='it'><meta charset='utf-8'>"
              "<meta name='viewport' content='width=device-width, initial-scale=1'>"
              "<title>Collega MyTIM</title><style>body{font:1rem system-ui;max-width:42rem;"
              "margin:2rem auto;padding:0 1rem;line-height:1.55}li{margin:1rem 0}"
              "a#bookmark{display:inline-block;padding:.5rem;border:2px dashed;border-radius:.5rem}"
              "</style><main><h1>Collega MyTIM</h1>" + body + "</main>"
              + (f"<script nonce='{nonce}'>{script}</script>" if script else "") + "</html>"),
        content_type="text/html", status=status, headers={**HEADERS, "Content-Security-Policy": csp},
    )


class StartView(HomeAssistantView):
    url = START_PATH
    name = "api:mytim:pair:start"
    requires_auth = False

    async def get(self, request: web.Request) -> web.Response:
        hass = request.app[KEY_HASS]
        flow, state = request.query.get("flow_id"), request.query.get("state")
        pair = hass.data[DATA_KEY].get(flow or "", state or "")
        if (flow is not None or state is not None) and (not pair or pair.used):
            return _page("<p>Abbinamento scaduto. Riavvia il collegamento in Home Assistant.</p>", status=410)
        remote = ""
        if pair:
            remote = (
                f"<p>Su un altro dispositivo apri <a href='{START_PATH}' target='_blank' rel='noreferrer'>"
                "la pagina del preferito</a> e usa il codice "
                f"<strong>{pair.code[:4]}-{pair.code[4:]}</strong>.</p>"
            )
        bookmark = await hass.async_add_executor_job(SOURCE.read_text, "utf-8")
        source = json.dumps(bookmark).replace("<", "\\u003c")
        return _page(
            "<ol><li>Trascina <a id='bookmark'>MyTIM → HA</a> nella barra dei preferiti. "
            "Su smartphone, <button id='copy' type='button'>copia il codice del preferito</button> "
            "e usalo come indirizzo di un nuovo preferito.</li>"
            f"<li><a id='open' href='{TIM_ORIGIN}/' rel='noreferrer'>Apri MyTIM e accedi</a>.</li>"
            "<li>Sulla home di MyTIM apri il preferito e poi completa il collegamento in Home Assistant.</li></ol>"
            + remote + "<p id='info' role='status'></p>",
            f"""
const q = new URLSearchParams(location.search);
history.replaceState(null, '', location.pathname);
const info = document.getElementById('info');
if (q.has('flow_id')) try {{
    info.textContent = 'L’abbinamento dura 10 minuti.';
    sessionStorage.setItem({json.dumps(STORAGE_KEY)}, JSON.stringify({{
        flow_id: q.get('flow_id'), state: q.get('state'), created: Date.now(),
    }}));
}} catch {{
    info.textContent = 'Memoria del browser non disponibile. Torna indietro e scegli il collegamento manuale.';
}}
const origin = location.origin;
const code = 'javascript:' + encodeURIComponent({source}.replace('/*__MYTIM_RECEIVER__*/ null',
    () => JSON.stringify(origin + {json.dumps(RECEIVE_PATH)})));
const bookmark = document.getElementById('bookmark');
bookmark.href = code;
bookmark.onclick = event => {{
    event.preventDefault();
    info.textContent = 'Trascina il preferito nella barra del browser, poi apri MyTIM.';
}};
if (q.has('flow_id')) {{
    const poll = setInterval(async () => {{
        try {{
            const result = await fetch({json.dumps(STATUS_PATH)}, {{
                method: 'POST', credentials: 'same-origin', redirect: 'error', cache: 'no-store',
                headers: {{'Content-Type': 'application/json'}},
                body: JSON.stringify({{flow_id: q.get('flow_id'), state: q.get('state')}}),
            }});
            if (result.status === 200) {{
                clearInterval(poll);
                window.close();
                info.textContent = 'Accesso verificato. Torna a Home Assistant.';
            }} else if (result.status === 410) {{
                clearInterval(poll);
                info.textContent = 'Abbinamento scaduto. Riavvialo da Home Assistant.';
            }}
        }} catch {{ /* Allow reconnecting until the pairing expires. */ }}
    }}, 2500);
    setTimeout(() => clearInterval(poll), {TTL * 1000});
}}
document.getElementById('copy').onclick = async () => {{
    try {{
        await navigator.clipboard.writeText(code);
        info.textContent = 'Codice del preferito copiato.';
    }} catch {{ prompt('Copia il codice del preferito:', code); }}
}};
""",
        )


class ReceiveView(HomeAssistantView):
    url = RECEIVE_PATH
    name = "api:mytim:pair:receive"
    requires_auth = False

    async def get(self, request: web.Request) -> web.Response:
        return _page(
            "<p id='info' role='status'>Collego la sessione MyTIM…</p>"
            "<form id='pair' hidden autocomplete='off'><label>Codice di abbinamento "
            "<input id='code' maxlength='9' placeholder='XXXX-XXXX' autocapitalize='characters' "
            "spellcheck='false' required></label> <button type='submit'>Collega MyTIM</button></form>",
            f"""
const fragment = location.hash.slice(1);
history.replaceState(null, '', location.pathname);
let token;
try {{ token = decodeURIComponent(fragment); }} catch {{ token = ''; }}
const info = document.getElementById('info');
const form = document.getElementById('pair');
const key = {json.dumps(STORAGE_KEY)};
let pairing;
try {{
    pairing = JSON.parse(sessionStorage.getItem(key));
    sessionStorage.removeItem(key);
}} catch {{}}
async function send(binding) {{
    if (!token) return;
    const button = form.querySelector('button');
    button.disabled = true;
    try {{
        const result = await fetch(location.pathname, {{
            method: 'POST', credentials: 'same-origin', redirect: 'error', cache: 'no-store',
            headers: {{'Content-Type': 'application/json'}},
            body: JSON.stringify({{...binding, token}}),
        }});
        if (result.ok) {{
            token = '';
            form.hidden = true;
            info.textContent = 'MyTIM collegato. Puoi tornare a Home Assistant.';
            window.close();
        }} else if (result.status === 403 && binding.code) {{
            info.textContent = 'Codice errato o scaduto. Verifica il codice in Home Assistant.';
        }} else {{
            token = '';
            form.hidden = true;
            info.textContent = result.status === 429 ? 'Troppi tentativi. Riprova tra qualche minuto.' :
                'Collegamento non riuscito. Riprova da Home Assistant o usa il collegamento manuale.';
        }}
    }} catch {{ info.textContent = 'Home Assistant non raggiungibile o sessione di accesso scaduta. Apri Home Assistant nello stesso browser, verifica l’accesso e ripeti il collegamento.'; }}
    finally {{ button.disabled = false; }}
}}
form.onsubmit = event => {{
    event.preventDefault();
    send({{code: document.getElementById('code').value}});
}};
if (!token) {{
    info.textContent = 'Nessuna sessione ricevuta. Accedi a MyTIM e usa il preferito.';
}} else if (pairing && Date.now() - pairing.created <= {TTL * 1000}) {{
    send({{flow_id: pairing.flow_id, state: pairing.state}});
}} else {{
    info.textContent = 'Inserisci il codice di abbinamento mostrato da Home Assistant.';
    form.hidden = false;
}}
""",
        )

    async def post(self, request: web.Request) -> web.Response:
        data, status = await _request_data(request)
        if data is None:
            return web.Response(status=status, headers=HEADERS)
        token = data.get("token")
        if not isinstance(token, str) or not TOKEN_RE.fullmatch(token):
            return web.Response(status=400, headers=HEADERS)
        hass = request.app[KEY_HASS]
        pending = hass.data[DATA_KEY]
        if isinstance(code := data.get("code"), str) and len(code) <= 16:
            flow, pair, status = pending.consume_code(code)
            if not pair:
                return web.Response(status=status, headers=HEADERS)
        elif binding := _binding(data):
            flow, state = binding
            pair = pending.consume(flow, state)
            if not pair:
                return web.Response(status=410, headers=HEADERS)
        else:
            return web.Response(status=400, headers=HEADERS)
        try:
            result = await hass.config_entries.flow.async_configure(flow, {CONF_REFRESH_TOKEN: token})
        except UnknownFlow:
            pending.discard_incomplete(flow)
            return web.Response(status=410, headers=HEADERS)
        pair.complete = result.get("step_id") in {"browser_done", "reconnect_done"}
        return web.Response(status=200 if pair.complete else 422, headers=HEADERS)


class StatusView(HomeAssistantView):
    url = STATUS_PATH
    name = "api:mytim:pair:status"
    requires_auth = False

    async def post(self, request: web.Request) -> web.Response:
        data, status = await _request_data(request)
        if data is None:
            return web.Response(status=status, headers=HEADERS)
        binding = _binding(data)
        if binding is None:
            return web.Response(status=400, headers=HEADERS)
        pair = request.app[KEY_HASS].data[DATA_KEY].get(*binding)
        if pair is None:
            return web.Response(status=410, headers=HEADERS)
        return web.Response(status=200 if pair.complete else 202, headers=HEADERS)


def _binding(data: dict) -> tuple[str, str] | None:
    flow, state = data.get("flow_id"), data.get("state")
    if isinstance(flow, str) and FLOW_RE.fullmatch(flow) and isinstance(state, str) and STATE_RE.fullmatch(state):
        return flow, state
    return None


def _origin(url: str) -> str | None:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc or "@" in parts.netloc:
        return None
    return f"{parts.scheme}://{parts.netloc}".lower()


def allowed_origins(hass: HomeAssistant, request: web.Request) -> set[str]:
    """Origins allowed to post a session: this request's own host, and Home Assistant's configured URLs.

    Behind a TLS-terminating proxy that Home Assistant does not trust (for example a Cloudflare tunnel to
    http://host:8123) the request reaches Home Assistant as plain HTTP while the browser sends an https
    Origin: the same host is accepted with either scheme. A different host is always refused.
    """
    host = request.host.lower()
    origins = {f"http://{host}", f"https://{host}"}
    for kwargs in ({"prefer_external": True}, {"prefer_external": False}, {"prefer_cloud": True}):
        try:
            if origin := _origin(get_url(hass, **kwargs)):
                origins.add(origin)
        except NoURLAvailableError:
            continue
    if is_cloud_connection(hass):
        origins.add(f"https://{host}")
    return origins


async def _request_data(request: web.Request) -> tuple[dict | None, int]:
    origin = _origin(request.headers.get("Origin", ""))
    if origin is None or origin not in allowed_origins(request.app[KEY_HASS], request):
        return None, 403
    if request.content_type != "application/json" or not 0 < (request.content_length or 0) <= MAX_BODY:
        return None, 400
    try:
        data = await request.json()
    except (ValueError, UnicodeDecodeError):
        return None, 400
    return (data, 200) if isinstance(data, dict) else (None, 400)
