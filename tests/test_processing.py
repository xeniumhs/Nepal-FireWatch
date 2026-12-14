import geopandas as gpd
import pandas as pd
from shapely.geometry import Polygon

from forestwatch.analytics import daily_counts, regional_counts
from forestwatch.processing import clean_detections, filter_detections, filter_to_nepal


def sample_firms_rows():
    return pd.DataFrame(
        {
            "latitude": [28.0, 28.0, 28.1, 28.2, 45.0],
            "longitude": [84.0, 84.0, 84.1, 84.0, 84.0],
            "acq_date": ["2025-01-01", "2025-01-01", "2025-01-02", "2025-01-01", "2025-01-01"],
            "satellite": ["N20", "N20", "N21", "N20", "N22"],
            "confidence": ["h", "h", "n", "l", "h"],
            "frp": [12, 12, 5, 1, 2],
        }
    )


def test_clean_removes_invalid_and_duplicate_rows_and_classifies_confidence():
    cleaned = clean_detections(sample_firms_rows())
    assert len(cleaned) == 4
    assert cleaned["is_high_confidence"].sum() == 2
    assert cleaned["is_high_confidence"].notna().all()
    assert cleaned["is_high_confidence"].dtype == bool
    assert set(cleaned["confidence_label"]) == {"High", "Nominal", "Low"}


def test_spatial_filter_and_administrative_join():
    country = gpd.GeoDataFrame(geometry=[Polygon([(80, 26), (89, 26), (89, 31), (80, 31)])], crs="EPSG:4326")
    province = gpd.GeoDataFrame(
        {"shapeName": ["Province A"]},
        geometry=[Polygon([(80, 26), (85, 26), (85, 31), (80, 31)])],
        crs="EPSG:4326",
    )
    cleaned = clean_detections(sample_firms_rows())
    in_nepal = filter_to_nepal(cleaned, country, province)
    assert len(in_nepal) == 3
    assert in_nepal["region"].eq("Province A").all()
    assert regional_counts(in_nepal)["detections"].sum() == 3


def test_filters_and_daily_summary():
    cleaned = clean_detections(sample_firms_rows())
    filtered = filter_detections(
        cleaned,
        "2025-01-01",
        "2025-01-01",
        ["High"],
        ["N20"],
    )
    assert len(filtered) == 1
    assert daily_counts(cleaned)["detections"].sum() == len(cleaned)
