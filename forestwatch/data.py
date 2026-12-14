"""External data acquisition for NASA FIRMS and geoBoundaries."""

import json
import logging
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import geopandas as gpd
import pandas as pd
import requests
import streamlit as st

FIRMS_SOURCES = (
    "VIIRS_NOAA20_NRT",
    "VIIRS_NOAA21_NRT",
    "VIIRS_SNPP_NRT",
)
FIRMS_BBOX = "80.0,26.3,88.3,30.5"
FIRMS_API = "https://firms.modaps.eosdis.nasa.gov/api/area/csv"
GEOboundaries_API = "https://www.geoboundaries.org/api/current/gbOpen/NPL"
CACHE_DIR = Path(__file__).resolve().parent.parent / "data" / "cache"
TIMEOUT_SECONDS = 40
CONNECT_TIMEOUT_SECONDS = 5
READ_TIMEOUT_SECONDS = 20
TOTAL_FETCH_TIMEOUT_SECONDS = 120
MAX_REQUEST_ATTEMPTS = 3
FIRMS_MAX_DAYS_PER_REQUEST = 5
FIRMS_MAX_DAYS = 30
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


def _cache_path(name):
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return CACHE_DIR / name


def _read_cached_csv(path):
    if path.exists():
        return pd.read_csv(path)
    return None


def _request_csv_chunk(url, deadline):
    """Fetch one FIRMS CSV chunk with bounded retries and no credential-bearing errors."""
    for attempt in range(1, MAX_REQUEST_ATTEMPTS + 1):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("NASA FIRMS total request deadline exceeded.")
        timeout = (
            min(CONNECT_TIMEOUT_SECONDS, remaining),
            min(READ_TIMEOUT_SECONDS, remaining),
        )
        try:
            response = requests.get(url, timeout=timeout)
        except requests.RequestException as exc:
            if attempt == MAX_REQUEST_ATTEMPTS:
                logger.warning("FIRMS transport failure type=%s", type(exc).__name__)
                raise RuntimeError(
                    f"NASA FIRMS request failed ({type(exc).__name__}) after retries."
                ) from None
            time.sleep(min(2 ** (attempt - 1), max(0, deadline - time.monotonic())))
            continue

        if response.status_code == 429 or response.status_code >= 500:
            if attempt == MAX_REQUEST_ATTEMPTS:
                raise RuntimeError(
                    f"NASA FIRMS remained unavailable (HTTP {response.status_code}) after retries."
                )
            retry_after = response.headers.get("Retry-After", "")
            try:
                delay = float(retry_after)
            except (TypeError, ValueError):
                delay = 2 ** (attempt - 1)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("NASA FIRMS total request deadline exceeded.")
            time.sleep(min(delay, remaining))
            continue

        if not response.ok:
            raise ValueError(
                f"NASA FIRMS returned HTTP {response.status_code}. "
                "Check the MAP_KEY, selected feed, and requested date range."
            )
        if (
            not response.text.strip()
            or "latitude" not in response.text.splitlines()[0].lower()
        ):
            raise ValueError("FIRMS returned an empty or unrecognized CSV response.")
        return pd.read_csv(pd.io.common.StringIO(response.text))

    raise RuntimeError("NASA FIRMS request failed after retries.")


@st.cache_data(ttl=900, show_spinner=False)
def load_firms_data(api_key, source, days):
    """Fetch recent FIRMS data in API-sized date batches; cache only complete windows."""
    if source not in FIRMS_SOURCES:
        raise ValueError(f"Unsupported FIRMS source: {source}")
    days = int(days)
    if not 1 <= days <= FIRMS_MAX_DAYS:
        raise ValueError(f"Observation window must be between 1 and {FIRMS_MAX_DAYS} days.")
    cache = _cache_path(f"firms_{source}_{days}d.csv")
    today = datetime.now(timezone.utc).date()
    chunks = []
    started_at = time.monotonic()
    deadline = started_at + TOTAL_FETCH_TIMEOUT_SECONDS
    try:
        for offset in range(0, days, FIRMS_MAX_DAYS_PER_REQUEST):
            chunk_days = min(FIRMS_MAX_DAYS_PER_REQUEST, days - offset)
            chunk_start = today - timedelta(days=days - offset - 1)
            if time.monotonic() >= deadline:
                raise TimeoutError("NASA FIRMS total request deadline exceeded.")
            url = (
                f"{FIRMS_API}/{api_key}/{source}/{FIRMS_BBOX}/"
                f"{chunk_days}/{chunk_start:%Y-%m-%d}"
            )
            chunks.append(_request_csv_chunk(url, deadline))

        raw = pd.concat(chunks, ignore_index=True).drop_duplicates()
        raw.to_csv(cache, index=False)
        start = today - timedelta(days=days - 1)
        request_count = len(chunks)
        duration = time.monotonic() - started_at
        logger.info(
            "FIRMS fetch succeeded source=%s days=%d batches=%d rows=%d duration_seconds=%.2f",
            source,
            days,
            request_count,
            len(raw),
            duration,
        )
        return raw, (
            f"NASA FIRMS live request at {datetime.now(timezone.utc):%Y-%m-%d %H:%M UTC}; "
            f"{days}-day window ({start} to {today} UTC), {request_count} API batch(es)"
        )
    except (RuntimeError, TimeoutError, ValueError, pd.errors.ParserError) as exc:
        failure = str(exc)
        logger.warning(
            "FIRMS fetch failed source=%s days=%d failure=%s",
            source,
            days,
            failure,
        )

    if failure:
        cached = _read_cached_csv(cache)
        if cached is not None and not cached.empty:
            modified = datetime.fromtimestamp(cache.stat().st_mtime, timezone.utc)
            logger.warning(
                "Using FIRMS cached snapshot source=%s days=%d modified_utc=%s",
                source,
                days,
                modified.isoformat(),
            )
            return cached, (
                f"NASA FIRMS cached snapshot from {modified:%Y-%m-%d %H:%M UTC}; "
                f"live request failed: {failure}"
            )
        raise RuntimeError(
            f"NASA FIRMS request failed and no cached snapshot is available: {failure}"
        )


def _fetch_boundary(level):
    cache = _cache_path(f"nepal_adm{level}.geojson")
    try:
        metadata_response = requests.get(
            f"{GEOboundaries_API}/ADM{level}/",
            timeout=TIMEOUT_SECONDS,
        )
        metadata_response.raise_for_status()
        metadata = metadata_response.json()
        geojson_url = metadata.get("gjDownloadURL")
        if not geojson_url:
            raise ValueError(f"geoBoundaries returned no GeoJSON URL for ADM{level}.")
        geojson_response = requests.get(geojson_url, timeout=TIMEOUT_SECONDS)
        geojson_response.raise_for_status()
        geojson = geojson_response.json()
        if not geojson.get("features"):
            raise ValueError(f"geoBoundaries ADM{level} GeoJSON contains no features.")
        cache.write_text(json.dumps(geojson), encoding="utf-8")
        return gpd.GeoDataFrame.from_features(geojson["features"], crs="EPSG:4326")
    except (requests.RequestException, ValueError, json.JSONDecodeError) as exc:
        if cache.exists():
            geojson = json.loads(cache.read_text(encoding="utf-8"))
            return gpd.GeoDataFrame.from_features(geojson["features"], crs="EPSG:4326")
        raise RuntimeError(
            f"Could not load geoBoundaries ADM{level} and no local boundary cache exists: {exc}"
        ) from exc


@st.cache_data(ttl=86400, show_spinner=False)
def load_nepal_boundaries():
    """Load cached or current Nepal ADM0 and ADM1 geoBoundaries geometries."""
    adm0 = _fetch_boundary(0)
    adm1 = _fetch_boundary(1)
    if adm0.crs is None:
        adm0 = adm0.set_crs("EPSG:4326")
    if adm1.crs is None:
        adm1 = adm1.set_crs("EPSG:4326")
    return {"ADM0": adm0.to_crs("EPSG:4326"), "ADM1": adm1.to_crs("EPSG:4326")}
