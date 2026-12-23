"""Minimal client for the two GRID Open Access GraphQL APIs.

Rate limits per GRID's help centre: Central Data 20/min; Series State 180/min
overall and 6/min per series. Ingestion must stay under these.
"""

from typing import Any

import httpx

BASE = "https://api-op.grid.gg"
CENTRAL_DATA = f"{BASE}/central-data/graphql"
SERIES_STATE = f"{BASE}/live-data-feed/series-state/graphql"


class GridError(RuntimeError):
    pass


class GridClient:
    def __init__(self, api_key: str, transport: httpx.BaseTransport | None = None):
        self._http = httpx.Client(
            headers={"x-api-key": api_key}, timeout=30, transport=transport
        )

    def query(self, url: str, query: str, variables: dict | None = None) -> dict[str, Any]:
        response = self._http.post(url, json={"query": query, "variables": variables or {}})
        response.raise_for_status()
        body = response.json()
        # GRID reports auth failures as HTTP 200 with an "errors" list.
        if body.get("errors"):
            raise GridError("; ".join(e.get("message", "unknown") for e in body["errors"]))
        return body["data"]

    def close(self) -> None:
        self._http.close()
