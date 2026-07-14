"""A thin, dependency-light client for the XIVAPI v2 (Boilmaster) API.

Reference: https://v2.xivapi.com/docs/welcome/

Every endpoint is read-only and requires no authentication. This module
knows nothing about Qt or the GUI so it can be reused or tested on its own.
"""

from __future__ import annotations

from typing import Any, Iterable, Optional, Union
from urllib.parse import urlencode

import requests

BASE_URL = "https://v2.xivapi.com/api"

# (connect, read) timeout in seconds. Kept modest so a stuck endpoint can't
# make the app hang on shutdown: the thread pool must join running workers on
# close, and a request can only be interrupted by hitting this timeout.
DEFAULT_TIMEOUT = (5.0, 15.0)

# Languages the API accepts for the `language` parameter.
LANGUAGES = ["en", "ja", "de", "fr", "chs", "cht", "kr"]

# Image formats the /asset endpoint can transcode game textures into.
ASSET_FORMATS = ["png", "jpg", "webp"]

# A curated set of broadly useful sheets, surfaced as quick-pick chips.
POPULAR_SHEETS = [
    "Item",
    "Action",
    "Status",
    "Quest",
    "BNpcName",
    "Recipe",
    "ContentFinderCondition",
    "Mount",
    "Companion",
    "Achievement",
    "Trait",
    "Emote",
    "Title",
    "Fate",
    "Leve",
    "Map",
]

# Sheets pre-loaded into the sheets field on first launch.
DEFAULT_SHEETS = ["Item", "Action", "Status", "Quest", "BNpcName", "Recipe"]

# Sheet-name suffixes that carry the `Icon` display field. Not exhaustive,
# only used to decide whether to bother requesting icons — the API degrades
# gracefully if a sheet lacks the field anyway.
Sheets = Iterable[str]
StrList = Union[str, Iterable[str], None]


class XIVAPIError(Exception):
    """Raised when the API returns a non-2xx response or a request fails.

    `code` mirrors the API's error code (or the HTTP status, or 0 for a
    transport-level failure). `message` is a human-readable explanation.
    """

    def __init__(self, code: int, message: str):
        self.code = code
        self.message = message
        super().__init__(f"HTTP {code}: {message}")


class XIVAPIClient:
    """Blocking HTTP client. Call its methods from a worker thread."""

    def __init__(
        self,
        base_url: str = BASE_URL,
        timeout: Union[float, tuple] = DEFAULT_TIMEOUT,
        session: Optional[requests.Session] = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = session or requests.Session()
        self.session.headers.setdefault(
            "User-Agent", "XIVAPI-Explorer/1.0 (local desktop app)"
        )

    # ------------------------------------------------------------------ #
    # Low-level plumbing
    # ------------------------------------------------------------------ #
    def _request(self, path: str, params: Optional[dict] = None) -> requests.Response:
        url = f"{self.base_url}{path}"
        try:
            resp = self.session.get(
                url, params=self._clean(params), timeout=self.timeout
            )
        except requests.RequestException as exc:
            raise XIVAPIError(0, f"Network error: {exc}") from exc
        if not resp.ok:
            raise self._error_from(resp)
        return resp

    def _get_json(self, path: str, params: Optional[dict] = None) -> Any:
        resp = self._request(path, params)
        try:
            return resp.json()
        except ValueError as exc:
            raise XIVAPIError(resp.status_code, "Malformed JSON in response") from exc

    @staticmethod
    def _clean(params: Optional[dict]) -> Optional[dict]:
        """Drop keys whose value is None or an empty string/list."""
        if not params:
            return None
        return {k: v for k, v in params.items() if v not in (None, "", [])}

    @staticmethod
    def _error_from(resp: requests.Response) -> XIVAPIError:
        code = resp.status_code
        message = resp.reason or "Request failed"
        try:
            data = resp.json()
        except ValueError:
            data = None
        # An intermediary (proxy/gateway) may return a non-object JSON body
        # such as a bare string or list — only read fields when it's a dict.
        if isinstance(data, dict):
            code = data.get("code", code)
            message = data.get("message", message)
        return XIVAPIError(code, message)

    @staticmethod
    def _join(value: StrList) -> Optional[str]:
        if value is None:
            return None
        if isinstance(value, str):
            return value
        return ",".join(str(v) for v in value)

    # ------------------------------------------------------------------ #
    # Endpoints
    # ------------------------------------------------------------------ #
    def versions(self) -> list[dict]:
        """List available game/schema versions."""
        return self._get_json("/version").get("versions", [])

    def sheets(self) -> list[str]:
        """List the names of every available data sheet."""
        data = self._get_json("/sheet")
        return [s["name"] for s in data.get("sheets", []) if "name" in s]

    def search(
        self,
        query: str,
        sheets: StrList,
        *,
        fields: StrList = None,
        transient: StrList = None,
        language: Optional[str] = None,
        limit: int = 50,
        cursor: Optional[str] = None,
        schema: Optional[str] = None,
        version: Optional[str] = None,
    ) -> dict:
        """Execute a search query across one or more sheets.

        When `cursor` is provided the query is continued from a previous
        page and the other query parameters are ignored (per the API's
        pagination contract).
        """
        if cursor:
            params = {"cursor": cursor, "limit": limit}
        else:
            params = {
                "query": query,
                "sheets": self._join(sheets),
                "fields": self._join(fields),
                "transient": self._join(transient),
                "language": language,
                "limit": limit,
                "schema": schema,
                "version": version,
            }
        return self._get_json("/search", params=params)

    def row(
        self,
        sheet: str,
        row: Union[int, str],
        *,
        fields: StrList = None,
        transient: StrList = None,
        language: Optional[str] = None,
        schema: Optional[str] = None,
        version: Optional[str] = None,
    ) -> dict:
        """Read a single row from a sheet with (optionally) filtered fields."""
        params = {
            "fields": self._join(fields),
            "transient": self._join(transient),
            "language": language,
            "schema": schema,
            "version": version,
        }
        return self._get_json(f"/sheet/{sheet}/{row}", params=params)

    def asset_url(
        self, path: str, fmt: str = "png", version: Optional[str] = None
    ) -> str:
        """Build a hotlinkable URL for a game asset (icon/image)."""
        params = {"path": path, "format": fmt}
        if version:
            params["version"] = version
        return f"{self.base_url}/asset?{urlencode(params)}"

    def asset_bytes(
        self, path: str, fmt: str = "png", version: Optional[str] = None
    ) -> bytes:
        """Fetch the raw bytes of a rendered game asset."""
        resp = self._request(
            "/asset", {"path": path, "format": fmt, "version": version}
        )
        return resp.content
