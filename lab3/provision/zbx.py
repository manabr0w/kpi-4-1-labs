"""Minimal Zabbix JSON-RPC API client and .env loader (standard library only)."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

API_URL = "http://localhost:8081/api_jsonrpc.php"
ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


def load_env(path: Path = ENV_FILE) -> dict[str, str]:
    env = {}
    for line in path.read_text().splitlines():
        if line.strip() and not line.lstrip().startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            env[key.strip()] = value.strip()
    return env


class ZabbixError(Exception):
    pass


class Zabbix:
    def __init__(self, url: str = API_URL) -> None:
        self.url = url
        self.token: str | None = None

    def call(self, method: str, params: Any) -> Any:
        payload = json.dumps({"jsonrpc": "2.0", "method": method, "params": params, "id": 1}).encode()
        headers = {"Content-Type": "application/json-rpc"}
        if self.token and method not in ("user.login", "apiinfo.version"):
            headers["Authorization"] = f"Bearer {self.token}"
        request = urllib.request.Request(self.url, payload, headers)
        with urllib.request.urlopen(request, timeout=120) as response:
            reply = json.load(response)
        if "error" in reply:
            raise ZabbixError(f"{method}: {reply['error'].get('data') or reply['error']}")
        return reply["result"]

    def login(self, user: str, *passwords: str) -> str:
        """Try the given passwords in order; returns the one that worked."""
        for password in passwords:
            try:
                self.token = self.call("user.login", {"username": user, "password": password})
                return password
            except ZabbixError:
                continue
        raise ZabbixError(f"cannot log in as {user}")

    def wait_ready(self, timeout: int = 300) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                self.call("apiinfo.version", {})
                return
            except (urllib.error.URLError, OSError, ZabbixError):
                time.sleep(3)
        raise ZabbixError("Zabbix API is not reachable")

    def one(self, method: str, params: dict[str, Any]) -> dict[str, Any] | None:
        result = self.call(method, params)
        return result[0] if result else None

    def require(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        found = self.one(method, params)
        if found is None:
            raise ZabbixError(f"{method}: nothing matches {params.get('filter') or params}")
        return found
