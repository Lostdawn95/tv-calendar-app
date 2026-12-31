"""
Diagnostics: is everything actually working?

Gathers operational health the user would otherwise dig out of the logs — which
API keys respond, how effective the caches are, whether the IMDb index exists,
and workbook status. The live API probes are the only thing here that touches
the network; each is a single cheap request behind a short timeout, and a failed
probe degrades to a red dot rather than breaking the panel.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .. import config
from ..infra import cache, http
from ..infra.logging_setup import get_logger

log = get_logger(__name__)


@dataclass
class ServiceCheck:
    name: str
    ok: bool
    detail: str


@dataclass
class Diagnostics:
    services: list[ServiceCheck] = field(default_factory=list)
    cache_rows: list[dict[str, Any]] = field(default_factory=list)
    cache_hits: int = 0
    cache_misses: int = 0
    imdb_index_present: bool = False
    imdb_index_detail: str = ""
    workbook_present: bool = False
    workbook_detail: str = ""
    generated_at: str = ""

    @property
    def cache_hit_rate(self) -> float:
        total = self.cache_hits + self.cache_misses
        return (self.cache_hits / total * 100.0) if total else 0.0


def _mask(secret: str) -> str:
    """Show only the ends of a key, so the panel confirms it without leaking it."""
    if not secret:
        return "(unset)"
    if len(secret) <= 8:
        return "•" * len(secret)
    return f"{secret[:4]}…{secret[-4:]}"


def _check_tmdb() -> ServiceCheck:
    try:
        data = http.get_json(
            f"{config.TMDB_API_BASE}/configuration",
            params={"api_key": config.TMDB_API_KEY}, timeout=6,
        )
        ok = bool(data and data.get("images"))
        return ServiceCheck("TMDB", ok, _mask(config.TMDB_API_KEY) if ok else "key rejected or unreachable")
    except Exception as exc:
        return ServiceCheck("TMDB", False, str(exc)[:60])


def _check_omdb() -> ServiceCheck:
    try:
        data = http.get_json(
            "https://www.omdbapi.com/",
            params={"i": "tt0944947", "apikey": config.OMDB_API_KEY}, timeout=6,
        )
        if data and data.get("Response") == "True":
            return ServiceCheck("OMDb", True, _mask(config.OMDB_API_KEY))
        reason = (data or {}).get("Error", "no response")
        return ServiceCheck("OMDb", False, str(reason)[:60])
    except Exception as exc:
        return ServiceCheck("OMDb", False, str(exc)[:60])


def _check_trakt() -> ServiceCheck:
    try:
        response = http.get(
            f"{config.TRAKT_API_BASE}/movies/anticipated",
            headers={
                "Content-Type": "application/json",
                "trakt-api-key": config.TRAKT_CLIENT_ID,
                "trakt-api-version": "2",
            },
            params={"page": 1, "limit": 1}, timeout=6,
        )
        ok = response.status_code == 200
        return ServiceCheck("Trakt", ok, _mask(config.TRAKT_CLIENT_ID) if ok else f"HTTP {response.status_code}")
    except Exception as exc:
        return ServiceCheck("Trakt", False, str(exc)[:60])


def _check_youtube() -> ServiceCheck:
    key = config.YT_API_KEY
    if not key:
        return ServiceCheck("YouTube", False, "(unset)")
    try:
        response = http.get(
            "https://www.googleapis.com/youtube/v3/search",
            params={"key": key, "q": "test", "part": "snippet", "maxResults": 1}, timeout=6,
        )
        ok = response.status_code == 200
        return ServiceCheck("YouTube", ok, _mask(key) if ok else f"HTTP {response.status_code}")
    except Exception as exc:
        return ServiceCheck("YouTube", False, str(exc)[:60])


def collect(check_services: bool = True) -> Diagnostics:
    """Assemble a diagnostics snapshot.

    Args:
        check_services: when False, skip the live API probes (fully offline) and
            report only cache / index / workbook status.
    """
    diag = Diagnostics(generated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"))

    if check_services:
        for probe in (_check_tmdb, _check_omdb, _check_trakt, _check_youtube):
            try:
                diag.services.append(probe())
            except Exception as exc:  # a probe must never break the panel
                diag.services.append(ServiceCheck(probe.__name__, False, str(exc)[:60]))

    try:
        rows = cache.all_stats()
        diag.cache_rows = sorted(rows, key=lambda r: -(r.get("hits", 0) + r.get("misses", 0)))
        diag.cache_hits = sum(r.get("hits", 0) for r in rows)
        diag.cache_misses = sum(r.get("misses", 0) for r in rows)
    except Exception as exc:
        log.warning("Could not read cache stats: %s", exc)

    try:
        from ..api.imdb_ratings import dataset_index

        diag.imdb_index_present = dataset_index.exists()
        if diag.imdb_index_present:
            size_mb = os.path.getsize(dataset_index.path) / 1_048_576
            diag.imdb_index_detail = f"{size_mb:.0f} MB"
        else:
            diag.imdb_index_detail = "not built — run tools/build_imdb_index.py"
    except Exception as exc:
        diag.imdb_index_detail = str(exc)[:60]

    try:
        path = config.DATA_FILE
        if os.path.isfile(path):
            diag.workbook_present = True
            stat = os.stat(path)
            modified = datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M")
            diag.workbook_detail = f"{stat.st_size / 1024:.0f} KB · modified {modified}"
        else:
            diag.workbook_detail = "not found"
    except Exception as exc:
        diag.workbook_detail = str(exc)[:60]

    return diag
