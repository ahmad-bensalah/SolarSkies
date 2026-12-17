"""iSolarCloud OAuth2: authorization URL, code -> token exchange, refresh, token file.

The token file (.sungrow_token.json, mode 600, gitignored) holds the access and refresh tokens.
Secrets are never printed. Settings come from .env: SUNGROW_APP_ID, SUNGROW_REDIRECT_URI (plus the
existing SUNGROW_API_BASE_URL, SUNGROW_APPKEY, SUNGROW_ACCESS_KEY = the portal's secret key).
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import requests

from solarskies.config import ROOT
from solarskies.stream.sungrow import OK, SungrowError

TOKEN_FILE = ROOT / ".sungrow_token.json"
WEB_HOST = {"gateway.isolarcloud.com.hk": ("web3.isolarcloud.com.hk", 2)}   # gateway host -> (web host, cloudId)


def _env(name: str) -> str:
    v = os.environ.get(name)
    if not v:
        raise SungrowError(f"{name} is missing in .env")
    return v


def auth_url() -> str:
    host = urlparse(_env("SUNGROW_API_BASE_URL")).hostname
    web, cloud = WEB_HOST[host]
    return (f"https://{web}/#/authorized-app?cloudId={cloud}&applicationId={_env('SUNGROW_APP_ID')}"
            f"&redirectUrl={_env('SUNGROW_REDIRECT_URI')}")


def code_from(text: str) -> str:
    """Accept the whole redirected address or just the code."""
    text = text.strip()
    if "code=" in text:
        q = parse_qs(urlparse(text.replace("#/", "")).query) or parse_qs(text.split("?", 1)[-1])
        return q["code"][0]
    return text


def _post(path: str, body: dict) -> dict:
    r = requests.post(_env("SUNGROW_API_BASE_URL") + path, json={"appkey": _env("SUNGROW_APPKEY"), **body},
                      headers={"x-access-key": _env("SUNGROW_ACCESS_KEY"), "Content-Type": "application/json"},
                      timeout=30)
    r.raise_for_status()
    resp = r.json()
    data = resp.get("result_data") or resp
    if resp.get("result_code", OK) != OK or "access_token" not in data:
        raise SungrowError(f"{path}: result_code={resp.get('result_code')} {resp.get('result_msg')}")
    return data


def _save(data: dict) -> dict:
    tok = {"access_token": data["access_token"], "refresh_token": data.get("refresh_token"),
           "expires_at": time.time() + int(data.get("expires_in", 3600))}
    TOKEN_FILE.touch(mode=0o600)
    TOKEN_FILE.write_text(json.dumps(tok))
    TOKEN_FILE.chmod(0o600)
    return tok


def exchange(code: str) -> dict:
    return _save(_post("/openapi/apiManage/token", {"code": code, "grant_type": "authorization_code",
                                                    "redirect_uri": _env("SUNGROW_REDIRECT_URI")}))


def refresh() -> dict:
    old = json.loads(TOKEN_FILE.read_text())
    return _save(_post("/openapi/apiManage/refreshToken", {"refresh_token": old["refresh_token"]}))


def access_token() -> str:
    """Current access token, refreshed when it expires within 5 minutes."""
    if not TOKEN_FILE.exists():
        raise SungrowError("no OAuth token yet: run scripts/sungrow_oauth.py")
    tok = json.loads(TOKEN_FILE.read_text())
    if tok["expires_at"] - time.time() < 300:
        tok = refresh()
    return tok["access_token"]
