"""Small blocking HTTP client for the nymphnerds.com API (see site/API.md).

Every call here blocks, so the plugin runs them on worker threads (see tasks.py).
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

DEFAULT_API_BASE = "https://nymphnerds.com/api/v1/mo2"
TIMEOUT = 20


class ApiError(Exception):
    def __init__(self, message: str, status: int = 0):
        super().__init__(message)
        self.status = status


class NymphApi:
    def __init__(self, base: str, api_key: str = "", user_agent: str = "NymphNerdsMO2"):
        self.base = (base or DEFAULT_API_BASE).rstrip("/")
        self.api_key = api_key
        self.user_agent = user_agent

    # -- plumbing ---------------------------------------------------------
    def _request(self, method: str, path: str, *, params: dict | None = None,
                 body: Any = None, auth: bool = True) -> tuple[int, Any]:
        url = f"{self.base}/{path.lstrip('/')}"
        if params:
            clean = {k: v for k, v in params.items() if v not in (None, "")}
            if clean:
                url += "?" + urllib.parse.urlencode(clean)

        data = None
        headers = {"User-Agent": self.user_agent, "Accept": "application/json"}
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if auth:
            if not self.api_key:
                raise ApiError("Not signed in to Nymph Nerds.", 401)
            headers["apikey"] = self.api_key

        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                status = resp.status
                raw = resp.read()
        except urllib.error.HTTPError as exc:
            raw = exc.read() or b""
            message = _error_message(raw) or exc.reason or "HTTP error"
            raise ApiError(f"{message} (HTTP {exc.code})", exc.code) from exc
        except urllib.error.URLError as exc:
            raise ApiError(f"Could not reach nymphnerds.com: {exc.reason}") from exc
        except TimeoutError as exc:
            raise ApiError("nymphnerds.com did not answer in time.") from exc

        if not raw:
            return status, None
        try:
            return status, json.loads(raw.decode("utf-8"))
        except ValueError as exc:
            raise ApiError("nymphnerds.com sent a response that is not JSON.", status) from exc

    def _get(self, path: str, **kw) -> Any:
        return self._request("GET", path, **kw)[1]

    # -- account ----------------------------------------------------------
    def validate(self) -> dict:
        """-> {"user_id", "name", "role", "profile_url"}"""
        return self._get("users/validate.json")

    def login(self, login: str, password: str, device: str) -> tuple[str, dict]:
        """Swap email/username + password for an API key. The password is never stored."""
        _, data = self._request("POST", "auth/login.json", auth=False,
                                body={"login": login, "password": password, "device": device})
        if not isinstance(data, dict) or not data.get("api_key"):
            raise ApiError("nymphnerds.com did not return an API key.")
        user = data.get("user") if isinstance(data.get("user"), dict) else {}
        return str(data["api_key"]), user

    def sso_poll(self, state: str) -> str | None:
        """Returns the API key once the user approved in the browser, else None."""
        status, data = self._request("GET", "sso/poll.json", params={"state": state}, auth=False)
        if status == 200 and isinstance(data, dict) and data.get("api_key"):
            return str(data["api_key"])
        return None

    # -- mods ---------------------------------------------------------------
    def mod_info(self, game: str, mod_id: int) -> dict:
        return self._get(f"games/{game}/mods/{mod_id}.json")

    def file_info(self, game: str, mod_id: int, file: str) -> dict:
        return self._get(f"games/{game}/mods/{mod_id}/files/{_seg(file)}.json")

    def download_links(self, game: str, mod_id: int, file: str,
                       key: str = "", expires: str = "") -> list[str]:
        data = self._get(f"games/{game}/mods/{mod_id}/files/{_seg(file)}/download_link.json",
                         params={"key": key, "expires": expires})
        if not isinstance(data, list) or not data:
            raise ApiError("nymphnerds.com returned no download link for this file.")
        urls = [str(item.get("URI")) for item in data if isinstance(item, dict) and item.get("URI")]
        if not urls:
            raise ApiError("nymphnerds.com returned no usable download link.")
        return urls

    def latest_versions(self, game: str, mod_ids: list[int]) -> dict[int, str]:
        status, data = self._request("POST", f"games/{game}/mods/versions.json",
                                     body={"mod_ids": mod_ids})
        if not isinstance(data, dict):
            return {}
        out: dict[int, str] = {}
        for k, v in data.items():
            try:
                out[int(k)] = str(v)
            except (TypeError, ValueError):
                continue
        return out


def _seg(text: str) -> str:
    return urllib.parse.quote(text, safe="")


def _error_message(raw: bytes) -> str:
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return ""
    if isinstance(data, dict):
        return str(data.get("message") or data.get("error") or "")
    return ""
