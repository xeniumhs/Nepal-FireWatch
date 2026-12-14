from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest
import requests

from forestwatch.data import FIRMS_MAX_DAYS, load_firms_data


def test_firms_rejects_window_over_dashboard_limit():
    with pytest.raises(ValueError, match=f"{FIRMS_MAX_DAYS} days"):
        load_firms_data("test-key", "VIIRS_NOAA20_NRT", FIRMS_MAX_DAYS + 1)


def test_http_error_does_not_expose_api_key(monkeypatch, tmp_path):
    api_key = "test-secret-key"
    response = Mock(ok=False, status_code=400)
    monkeypatch.setattr("forestwatch.data.requests.get", Mock(return_value=response))
    monkeypatch.setattr("forestwatch.data._cache_path", lambda name: tmp_path / name)
    load_firms_data.clear()

    with pytest.raises(RuntimeError) as error:
        load_firms_data(api_key, "VIIRS_NOAA20_NRT", 5)

    message = str(error.value)
    assert "HTTP 400" in message
    assert api_key not in message


def test_thirty_day_window_uses_six_consecutive_five_day_batches(monkeypatch, tmp_path):
    urls = []
    now = datetime.now(timezone.utc).date()

    def fake_get(url, timeout):
        urls.append(url)
        latitude = 20 + len(urls)
        return Mock(
            ok=True,
            status_code=200,
            text=f"latitude,longitude\n{latitude},84.0\n",
        )

    monkeypatch.setattr("forestwatch.data.requests.get", fake_get)
    monkeypatch.setattr("forestwatch.data._cache_path", lambda name: tmp_path / name)
    load_firms_data.clear()

    raw, note = load_firms_data("test-key", "VIIRS_NOAA20_NRT", 30)

    starts = [url.rsplit("/", 1)[-1] for url in urls]
    assert len(urls) == 6
    assert starts == [
        (now - timedelta(days=offset)).isoformat()
        for offset in range(29, -1, -5)
    ]
    assert all(url.split("/")[-2] == "5" for url in urls)
    assert len(raw) == 6
    assert "30-day window" in note


def test_transport_retries_are_bounded_and_do_not_leak_key(monkeypatch, tmp_path):
    api_key = "private-test-key"
    calls = []

    def fail_with_sensitive_url(url, timeout):
        calls.append(url)
        raise requests.Timeout(f"timed out for {url}")

    monkeypatch.setattr("forestwatch.data.requests.get", fail_with_sensitive_url)
    monkeypatch.setattr("forestwatch.data._cache_path", lambda name: tmp_path / name)
    monkeypatch.setattr("forestwatch.data.time.sleep", lambda seconds: None)
    load_firms_data.clear()

    with pytest.raises(RuntimeError) as error:
        load_firms_data(api_key, "VIIRS_NOAA20_NRT", 1)

    assert len(calls) == 3
    assert api_key not in str(error.value)
