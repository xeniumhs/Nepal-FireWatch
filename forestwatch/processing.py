"""Validation, normalization, spatial filtering and dashboard filters."""

import geopandas as gpd
import pandas as pd

REQUIRED_COLUMNS = {"latitude", "longitude", "acq_date", "satellite", "confidence"}
OPTIONAL_NUMERIC_COLUMNS = ("frp", "bright_ti4", "bright_ti5", "scan", "track")


def clean_detections(raw):
    """Normalize FIRMS column names and remove unusable or duplicate observations."""
    if raw is None or raw.empty:
        return pd.DataFrame(columns=["latitude", "longitude", "acq_date"])
    data = raw.copy()
    data.columns = [str(column).strip().lower() for column in data.columns]
    missing = REQUIRED_COLUMNS.difference(data.columns)
    if missing:
        raise ValueError(f"FIRMS response is missing required columns: {', '.join(sorted(missing))}")

    for column in ("latitude", "longitude") + OPTIONAL_NUMERIC_COLUMNS:
        if column in data:
            data[column] = pd.to_numeric(data[column], errors="coerce")
    data["acq_date"] = pd.to_datetime(data["acq_date"], errors="coerce").dt.normalize()
    data["satellite"] = data["satellite"].astype("string").str.strip()
    data["confidence"] = data["confidence"].astype("string").str.strip()

    valid = (
        data["latitude"].between(-90, 90)
        & data["longitude"].between(-180, 180)
        & data["acq_date"].notna()
        & data["satellite"].notna()
        & data["confidence"].notna()
    )
    data = data.loc[valid].copy()
    data = data.drop_duplicates()
    confidence_text = data["confidence"].str.lower()
    confidence_numeric = pd.to_numeric(data["confidence"], errors="coerce")
    data["confidence_label"] = confidence_text.map(
        {"h": "High", "high": "High", "n": "Nominal", "nominal": "Nominal", "l": "Low", "low": "Low"}
    )
    data["confidence_label"] = data["confidence_label"].fillna(
        confidence_numeric.map(
            lambda value: "High" if value >= 80 else ("Nominal" if value >= 30 else "Low")
        )
    )
    data["is_high_confidence"] = (
        confidence_text.isin(["h", "high"])
        | confidence_numeric.ge(80).fillna(False)
    ).astype(bool)
    if "acq_time" in data.columns:
        data["acq_time"] = data["acq_time"].astype("string").str.zfill(4)
    return data.reset_index(drop=True)


def filter_to_nepal(data, adm0, adm1):
    """Keep detections intersecting Nepal and attach ADM1 names when available."""
    if data.empty:
        result = data.copy()
        result["region"] = pd.Series(dtype="string")
        return result
    points = gpd.GeoDataFrame(
        data.copy(),
        geometry=gpd.points_from_xy(data["longitude"], data["latitude"]),
        crs="EPSG:4326",
    )
    country = adm0.to_crs("EPSG:4326").geometry.union_all()
    points = points.loc[points.geometry.intersects(country)].copy()
    if points.empty:
        points["region"] = pd.Series(dtype="string")
        return points

    region_column = next(
        (
            column
            for column in ("shapeName", "shape_name", "name", "NAME_1")
            if column in adm1.columns
        ),
        None,
    )
    if region_column:
        regions = adm1[[region_column, "geometry"]].to_crs("EPSG:4326").rename(
            columns={region_column: "region"}
        )
        joined = gpd.sjoin(points, regions, how="left", predicate="within")
        joined = joined.drop(columns=["index_right"], errors="ignore")
        return joined.reset_index(drop=True)
    points["region"] = pd.NA
    return points.reset_index(drop=True)


def filter_detections(data, start_date, end_date, confidence_labels, satellites):
    """Apply date, confidence and satellite filters without mutating source rows."""
    start = pd.Timestamp(start_date).normalize()
    end = pd.Timestamp(end_date).normalize()
    return data.loc[
        data["acq_date"].between(start, end)
        & data["confidence_label"].isin(confidence_labels)
        & data["satellite"].astype(str).isin([str(item) for item in satellites])
    ].copy()
