"""iSolarCloud OpenAPI client: login, token reuse, one automatic re-login when the token expires."""

from __future__ import annotations

import os
from dataclasses import dataclass

import requests

import solarskies.config  # noqa: F401  (loads .env on import)

OK = "1"


class SungrowError(RuntimeError):
    pass


@dataclass
class SungrowSettings:
    base_url: str
    appkey: str
    access_key: str
    account: str
    password: str

    def __repr__(self) -> str:   # never show credentials
        return f"SungrowSettings(base_url={self.base_url!r})"

    @classmethod
    def from_env(cls) -> "SungrowSettings":
        def need(name: str) -> str:
            value = os.environ.get(name)
            if not value:
                raise SungrowError(f"{name} is missing in .env")
            return value
        return cls(need("SUNGROW_API_BASE_URL"), need("SUNGROW_APPKEY"), need("SUNGROW_ACCESS_KEY"),
                   need("SUNGROW_USER_ACCOUNT"), need("SUNGROW_USER_PASSWORD"))


class SungrowClient:
    def __init__(self, settings: SungrowSettings | None = None, session: requests.Session | None = None,
                 timeout: float = 30):
        self.settings = settings or SungrowSettings.from_env()
        self.session = session or requests.Session()
        self.timeout = timeout
        self.token: str | None = None
        self.logins = 0

    def _post(self, path: str, body: dict) -> dict:
        r = self.session.post(
            self.settings.base_url + path,
            json={"appkey": self.settings.appkey, **body},
            headers={"x-access-key": self.settings.access_key, "Content-Type": "application/json"},
            timeout=self.timeout,
        )
        r.raise_for_status()
        return r.json()

    def login(self) -> str:
        resp = self._post("/openapi/login", {"user_account": self.settings.account,
                                             "user_password": self.settings.password})
        token = (resp.get("result_data") or {}).get("token")
        if resp.get("result_code") != OK or not token:
            raise SungrowError(f"login failed: result_code={resp.get('result_code')} {resp.get('result_msg')}")
        self.token, self.logins = token, self.logins + 1
        return token

    def call(self, path: str, body: dict) -> dict:
        """Call with the current token; on any API error, log in again once and retry (expired token)."""
        for attempt in (1, 2):
            if self.token is None:
                self.login()
            resp = self._post(path, {"token": self.token, **body})
            if resp.get("result_code") == OK:
                return resp.get("result_data") or {}
            self.token = None
        raise SungrowError(f"{path} failed after re-login: result_code={resp.get('result_code')} "
                           f"{resp.get('result_msg')}")

    def realtime(self, ps_key: str, point_ids: list[str]) -> list[dict]:
        data = self.call("/openapi/getPVInverterRealTimeData",
                         {"ps_key_list": [ps_key], "point_id_list": point_ids})
        if data.get("fail_ps_key_list"):
            raise SungrowError(f"no data for {data['fail_ps_key_list']}")
        return [d["device_point"] for d in data.get("device_point_list", [])]
