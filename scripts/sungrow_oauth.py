"""One-time OAuth2 authorization for the iSolarCloud app, then a read-only test of the live data.

    uv run python scripts/sungrow_oauth.py

1. prints the authorization address: open it, sign in with the iSolarCloud account, choose the plant, approve
2. the browser is sent to the redirect address (the page may not load: that is fine)
3. this script listens on the redirect address (localhost:8000), catches the code and exchanges it for tokens
Secrets are never printed.
"""

from __future__ import annotations

import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from solarskies.stream import oauth  # noqa: E402
from solarskies.stream.sungrow import SungrowError  # noqa: E402


def wait_for_code(timeout: int = 600) -> str:
    """Listen on the redirect address until the browser comes back with ?code=..."""
    redirect = urlparse(oauth._env("SUNGROW_REDIRECT_URI"))
    got: dict = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            q = parse_qs(urlparse(self.path).query)
            if urlparse(self.path).path == redirect.path and "code" in q:
                got["code"] = q["code"][0]
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers()
            self.wfile.write(b"<h2>SolarSkies: authorization received. You can close this tab.</h2>" if got
                             else b"<h2>Waiting for the iSolarCloud redirect...</h2>")

        def log_message(self, *a):  # keep the code out of the terminal
            pass

    server = HTTPServer(("127.0.0.1", redirect.port or 80), Handler)
    server.timeout = 2
    end = time.time() + timeout
    while "code" not in got and time.time() < end:
        server.handle_request()
    server.server_close()
    if "code" not in got:
        raise SungrowError("no authorization received before the timeout")
    return got["code"]


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "test":
        pass
    else:
        print("1. Open this address in a browser, sign in, choose the plant and approve:\n\n   " + oauth.auth_url() + "\n")
        print("2. Waiting for the browser to come back to " + oauth._env("SUNGROW_REDIRECT_URI") + " (10 minutes)...", flush=True)
        oauth.exchange(wait_for_code())
        print("token saved to .sungrow_token.json (mode 600)\n", flush=True)
    base, key = oauth._env("SUNGROW_API_BASE_URL"), oauth._env("SUNGROW_APPKEY")
    tok = oauth.access_token()

    def call(path: str, body: dict) -> dict:
        r = requests.post(base + path, json={"appkey": key, **body}, timeout=30,
                          headers={"x-access-key": oauth._env("SUNGROW_ACCESS_KEY"),
                                   "Authorization": f"Bearer {tok}", "Content-Type": "application/json"})
        return r.json()

    for path, body in [("/openapi/getPVInverterRealTimeData",
                        {"ps_key_list": ["1730443_55_1_1"], "point_id_list": ["13003", "13119"]}),
                       ("/openapi/getPowerStationRealTimeData",
                        {"ps_id_list": ["1730443"], "point_id_list": ["83022", "83033", "83024"]})]:
        resp = call(path, body)
        data = resp.get("result_data") or {}
        print(f"{path}: result_code={resp.get('result_code')} {resp.get('result_msg')}")
        pts = [p.get("device_point", p) for p in data.get("device_point_list", [])]
        for p in pts:
            vals = {k: v for k, v in p.items() if k.startswith("p") and k[1:].isdigit() and v not in (None, "")}
            print(f"  device_time={p.get('device_time')} non-null points={len(vals)} {dict(list(vals.items())[:12])}")
        if not pts and data:
            print("  keys:", list(data)[:10], str(data)[:300])


if __name__ == "__main__":
    try:
        main()
    except SungrowError as e:
        sys.exit(str(e))
