"""Thin TMDB API client: auth, retries, and polite rate limiting."""
from __future__ import annotations

import os
import threading
import time

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

BASE_URL = "https://api.themoviedb.org/3"


class TMDBClient:
    def __init__(self, token: str | None = None, max_rps: float = 20.0):
        token = token or os.environ.get("TMDB_TOKEN")
        if not token:
            raise RuntimeError(
                "Set TMDB_TOKEN to your TMDB API Read Access Token (v4 bearer token)."
            )
        self.session = requests.Session()
        self.session.headers.update(
            {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        )
        retry = Retry(
            total=5,
            backoff_factor=1.0,
            status_forcelist=(429, 500, 502, 503, 504),
            respect_retry_after_header=True,
            allowed_methods=("GET",),
        )
        self.session.mount("https://", HTTPAdapter(max_retries=retry))
        self._min_interval = 1.0 / max_rps
        self._last_call = 0.0
        self._lock = threading.Lock()
        self.calls = 0

    def _throttle(self) -> None:
        with self._lock:
            wait = self._last_call + self._min_interval - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self._last_call = time.monotonic()

    def get(self, path: str, **params) -> dict:
        self._throttle()
        resp = self.session.get(f"{BASE_URL}{path}", params=params, timeout=30)
        resp.raise_for_status()
        self.calls += 1
        return resp.json()
