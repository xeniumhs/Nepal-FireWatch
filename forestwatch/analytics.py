"""Tabular temporal and administrative summaries."""

import pandas as pd


def daily_counts(data, cadence="daily"):
    """Return observed detection counts by day or ISO week."""
    if data.empty:
        return pd.DataFrame(columns=["date", "detections"])
    dates = pd.to_datetime(data["acq_date"])
    if cadence == "weekly":
        periods = dates.dt.to_period("W-SUN")
        counts = periods.value_counts().sort_index()
        return pd.DataFrame(
            {
                "date": counts.index.map(lambda period: period.start_time),
                "detections": counts.to_numpy(),
            }
        )
    counts = dates.value_counts().sort_index()
    return pd.DataFrame({"date": counts.index, "detections": counts.to_numpy()})


def regional_counts(data):
    """Count detections by available administrative region."""
    if data.empty or "region" not in data:
        return pd.DataFrame(columns=["region", "detections"])
    return (
        data.dropna(subset=["region"])
        .groupby("region", as_index=False)
        .size()
        .rename(columns={"size": "detections"})
        .sort_values("detections", ascending=True)
    )
