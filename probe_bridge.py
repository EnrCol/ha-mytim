"""Run the MyTIM probe on request over a local, private Unix socket."""
import datetime
import fcntl
import json
import socketserver
import subprocess
from pathlib import Path

SOCKET = Path("/opt/ha-test/config/.mytim-probe/check.sock")


def result(status):
    return {"status": status, "checked_at": datetime.datetime.now(datetime.UTC).isoformat()}


def check():
    with (Path.home() / "session.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return result("browser_open")
        try:
            process = subprocess.run(
                ["/usr/bin/xvfb-run", "-a", "/usr/bin/python3",
                 "/opt/mytim-probe/session_probe.py"],
                capture_output=True, text=True, timeout=110, check=False,
            )
            return json.loads(process.stdout)
        except (OSError, ValueError, subprocess.SubprocessError):
            return result("probe_error")


class ProbeRequest(socketserver.StreamRequestHandler):
    def handle(self):
        self.request.settimeout(3)
        if self.rfile.readline(16) == b"check\n":
            self.wfile.write(json.dumps(check()).encode() + b"\n")


if __name__ == "__main__":
    SOCKET.unlink(missing_ok=True)
    with socketserver.UnixStreamServer(str(SOCKET), ProbeRequest) as server:
        SOCKET.chmod(0o600)
        server.serve_forever()
