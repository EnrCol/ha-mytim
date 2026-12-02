#!/usr/bin/env python3
"""Check whether MyTIM still accepts the dedicated Chromium profile."""
import datetime
import json
import os
import select
import subprocess
import sys
import time
from pathlib import Path

from portal import open_page, read_account

PROFILE = Path.home() / "chromium"
LOGIN_URL = "https://mytim.tim.it/"
CLASSIFY_PAGE = r"""
(() => {
    if (location.protocol === 'chrome-error:') return 'network_error';
    const isPortal = location.hostname === 'mytim.tim.it';
    const isTimLogin = location.hostname === 'api.tim.it' &&
        location.pathname.startsWith('/auth/oauth/v2/authorize/');
    if (!isPortal && !isTimLogin) return 'loading';
    if (document.readyState === 'complete' &&
        /access denied|request blocked|accesso negato/i.test(document.title)
    ) return 'access_denied';
    if ([...document.querySelectorAll('input[type=password]')].some(
        input => input.getClientRects().length > 0
    )) return 'login_required';
    if (isPortal && document.querySelector('a[title="linea"]') &&
        /credito (?:residuo|disponibile)/i.test(document.body?.innerText || '')
    ) return 'authenticated';
    if (isPortal && [...document.querySelectorAll('a')].some(
        link => link.getClientRects().length > 0 &&
            link.innerText.trim() === 'Vedi le tue fatture'
    )) return 'authenticated';
    return 'loading';
})()
"""


class DevTools:
    def __init__(self, request_fd, response_fd):
        self.request_fd = request_fd
        self.response_fd = response_fd
        self.buffer = b""
        self.request_id = 0

    def send(self, method, params=None, session=None):
        self.request_id += 1
        request = {"id": self.request_id, "method": method}
        if params is not None:
            request["params"] = params
        if session is not None:
            request["sessionId"] = session
        os.write(self.request_fd, json.dumps(request).encode() + b"\0")
        deadline = time.monotonic() + 8
        while True:
            while b"\0" in self.buffer:
                message, self.buffer = self.buffer.split(b"\0", 1)
                response = json.loads(message)
                if response.get("id") != self.request_id:
                    continue
                if "error" in response:
                    raise RuntimeError("Chromium rejected the command")
                return response.get("result", {})
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([self.response_fd], [], [], remaining)[0]:
                raise TimeoutError("Chromium did not answer")
            chunk = os.read(self.response_fd, 65536)
            if not chunk:
                raise RuntimeError("Chromium closed the connection")
            self.buffer += chunk


def check():
    child_input, request_fd = os.pipe()
    response_fd, child_output = os.pipe()
    # Chromium reserves descriptors 3 and 4 for null-delimited DevTools messages.
    launcher = (
        "import os,sys; source=os.dup(int(sys.argv[1])); "
        "sink=os.dup(int(sys.argv[2])); os.dup2(source,3); os.dup2(sink,4); "
        "os.set_inheritable(3,True); os.set_inheritable(4,True); "
        "os.execv(sys.argv[3],sys.argv[3:])"
    )
    display_args = [] if os.environ.get("DISPLAY") else ["--headless"]
    browser = subprocess.Popen(
        [
            sys.executable, "-c", launcher, str(child_input), str(child_output),
            "/usr/bin/chromium", *display_args, "--no-first-run",
            "--no-default-browser-check", "--lang=it",
            "--remote-debugging-pipe", f"--user-data-dir={PROFILE}", "about:blank",
        ],
        pass_fds=(child_input, child_output),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    os.close(child_input)
    os.close(child_output)
    devtools = DevTools(request_fd, response_fd)
    try:
        session = open_page(devtools, LOGIN_URL)
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            response = devtools.send(
                "Runtime.evaluate", {"expression": CLASSIFY_PAGE}, session
            )
            state = response.get("result", {}).get("value")
            if state == "authenticated":
                try:
                    return {"status": state, **read_account(devtools, session)}
                except (OSError, RuntimeError, KeyError, ValueError):
                    return {"status": state, "invoices_status": "portal_error",
                            "credit_status": "portal_error"}
            if state in {"login_required", "network_error", "access_denied"}:
                return {"status": state}
            time.sleep(1)
        return {"status": "page_unrecognized"}
    finally:
        try:
            devtools.send("Browser.close")
        except (OSError, RuntimeError):
            pass
        try:
            browser.wait(timeout=8)
        except subprocess.TimeoutExpired:
            browser.terminate()
            browser.wait(timeout=8)
        finally:
            os.close(request_fd)
            os.close(response_fd)


if __name__ == "__main__":
    try:
        outcome = check()
    except (OSError, RuntimeError, subprocess.SubprocessError, KeyError, ValueError) as error:
        outcome = {"status": f"browser_error:{type(error).__name__}"}
    print(json.dumps({
        "checked_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        **outcome,
    }))
    sys.exit(0 if outcome["status"] == "authenticated" else 1)
