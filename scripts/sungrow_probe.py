"""Probe the Sungrow iSolarCloud OpenAPI: login, plant list, device list, live data.

Credentials come from .env (see .env.example). Nothing secret lives in this file.
Usage:
    python scripts/sungrow_probe.py                     # login + plant list
    python scripts/sungrow_probe.py --ps-id 1234567     # + device list of that plant
    python scripts/sungrow_probe.py --ps-key 1234567_1_1_1 --points 13003,13119   # + live data
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import requests

ENV_FILE = Path(os.environ.get("SOLARSKIES_ENV", Path(__file__).resolve().parents[1] / ".env"))


def load_env(path: Path = ENV_FILE) -> None:
    """Minimal .env loader (no extra dependency). Existing environment variables win."""
    if not path.exists():
        raise SystemExit(f"{path} not found. Copy .env.example to .env and fill it in.")
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


def env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise SystemExit(f"{name} is missing in .env")
    return value


load_env()
BASE = env("SUNGROW_API_BASE_URL")
APPKEY = env("SUNGROW_APPKEY")
HEADERS = {"x-access-key": env("SUNGROW_ACCESS_KEY"), "Content-Type": "application/json"}


def call(path: str, body: dict) -> dict:
    r = requests.post(BASE + path, json={"appkey": APPKEY, **body}, headers=HEADERS, timeout=30)
    r.raise_for_status()
    return r.json()


def status(resp: dict) -> str:
    return f"result_code={resp.get('result_code')} result_msg={resp.get('result_msg')}"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ps-id", help="plant id from the plant list")
    ap.add_argument("--ps-key", help="device ps_key from the device list")
    ap.add_argument("--points", default="13003,13119", help="comma-separated point ids")
    args = ap.parse_args()

    # 1) Login (the response holds the token: print only the status)
    login = call("/openapi/login", {
        "user_account": env("SUNGROW_USER_ACCOUNT"),
        "user_password": env("SUNGROW_USER_PASSWORD"),
    })
    print("login:", status(login))
    token = login["result_data"]["token"]

    # 2) Plant list
    plants = call("/openapi/getPowerStationList", {"token": token, "curPage": 1, "size": 10})
    print("plants:", json.dumps(plants, indent=2, ensure_ascii=False))

    # 3) Devices of a plant
    if args.ps_id:
        devices = call("/openapi/getDeviceList", {"token": token, "ps_id": args.ps_id, "curPage": 1, "size": 20})
        print("devices:", json.dumps(devices, indent=2, ensure_ascii=False))

    # 4) Live data
    if args.ps_key:
        data = call("/openapi/getPVInverterRealTimeData", {
            "token": token,
            "ps_key_list": [args.ps_key],
            "point_id_list": args.points.split(","),
        })
        print("live:", json.dumps(data, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
