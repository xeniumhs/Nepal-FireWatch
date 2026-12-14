import os
from datetime import date
from pathlib import Path
import time

import pandas as pd
import streamlit as st
from dotenv import load_dotenv
from streamlit.errors import StreamlitSecretNotFoundError
from streamlit_folium import st_folium

from forestwatch.analytics import daily_counts, regional_counts
from forestwatch.data import (
    FIRMS_SOURCES,
    load_firms_data,
    load_nepal_boundaries,
)
from forestwatch.operations import SlidingWindowLimiter
from forestwatch.processing import clean_detections, filter_detections
from forestwatch.visualizations import detection_map, temporal_chart

load_dotenv(Path(__file__).resolve().with_name(".env"))


@st.cache_resource
def get_fetch_limiter():
    return SlidingWindowLimiter(limit=12, window_seconds=600)


st.set_page_config(
    page_title="Nepal ForestWatch",
    page_icon="🌲",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    .block-container {padding-top: 1.6rem; padding-bottom: 2rem;}
    [data-testid="stMetric"] {
        background: var(--secondary-background-color);
        border: 1px solid rgba(128, 128, 128, .18);
        padding: 1rem 1.1rem;
        border-radius: .6rem;
    }
    .source-note {font-size: .88rem; opacity: .82;}
    </style>
    """,
    unsafe_allow_html=True,
)

st.title("Nepal ForestWatch")
st.caption("Satellite-based active fire monitoring · Nepal")

try:
    configured_api_key = st.secrets.get("FIRMS_MAP_KEY", os.getenv("FIRMS_MAP_KEY", ""))
except StreamlitSecretNotFoundError:
    configured_api_key = os.getenv("FIRMS_MAP_KEY", "")

with st.sidebar:
    st.header("Data & filters")
    if configured_api_key.strip():
        st.caption("NASA FIRMS key is configured server-side.")
    else:
        st.warning("Set FIRMS_MAP_KEY in your local .env file or hosting secrets.")
    source = st.selectbox("VIIRS feed", FIRMS_SOURCES, index=0)
    days = st.slider("Recent observation window (days)", 1, 30, 30)
    fetch = st.button("Fetch latest detections", type="primary", use_container_width=True)
    st.divider()
    st.caption("Date, confidence and satellite filters are available after data loads.")

if "detections" not in st.session_state:
    st.session_state.detections = None
    st.session_state.data_source_note = ""

if fetch:
    if not configured_api_key.strip():
        st.error("Configure FIRMS_MAP_KEY in .env or your hosting provider's secrets.")
    else:
        now = time.time()
        last_fetch = st.session_state.get("last_fetch_at", 0)
        session_wait = 60 - (now - last_fetch)
        if session_wait > 0:
            st.warning(f"Please wait {int(session_wait) + 1} seconds before fetching again.")
        else:
            allowed, retry_after = get_fetch_limiter().acquire()
            if not allowed:
                st.warning(
                    "The shared dashboard fetch limit has been reached. "
                    f"Try again in about {retry_after} seconds."
                )
            else:
                st.session_state.last_fetch_at = now
                with st.spinner(
                    f"Fetching a {days}-day FIRMS window in {(days + 4) // 5} API batch(es)…"
                ):
                    try:
                        raw, retrieval_note = load_firms_data(
                            configured_api_key.strip(), source, days
                        )
                        boundaries = load_nepal_boundaries()
                        cleaned = clean_detections(raw)
                        # Spatial filtering and region attribution use the same boundary vintage.
                        from forestwatch.processing import filter_to_nepal

                        cleaned = filter_to_nepal(
                            cleaned, boundaries["ADM0"], boundaries["ADM1"]
                        )
                        st.session_state.detections = cleaned
                        st.session_state.boundaries = boundaries
                        st.session_state.data_source_note = retrieval_note
                        st.session_state.selected_source = source
                        st.success(f"Loaded {len(cleaned):,} Nepal detections.")
                    except (RuntimeError, TimeoutError, ValueError) as exc:
                        st.error(f"Could not load live data: {exc}")

data = st.session_state.detections
if data is None:
    st.info(
        "Configure NASA FIRMS MAP_KEY in the project .env file (or hosting secrets), "
        "then select **Fetch latest detections**. No example or simulated observations are included."
    )
    st.markdown(
        """
        **Data window:** NASA FIRMS limits each area request to 5 days. The dashboard
        fetches up to 30 days in consecutive batches, then filters those observations
        by the selected date range.

        **Get a key:** [NASA FIRMS MAP_KEY request](https://firms.modaps.eosdis.nasa.gov/api/area/)
        """
    )
    st.stop()

if data.empty:
    st.warning(
        "The request completed, but no detections fell within Nepal for this feed and "
        "observation window. Try another VIIRS feed or a longer window."
    )
    st.stop()

start_date = data["acq_date"].min().date()
end_date = data["acq_date"].max().date()
with st.sidebar:
    date_range = st.date_input(
        "Acquisition date",
        value=(start_date, end_date),
        min_value=start_date,
        max_value=end_date,
    )
    confidences = sorted(data["confidence_label"].dropna().unique().tolist())
    confidence_filter = st.multiselect("Confidence", confidences, default=confidences)
    satellites = sorted(data["satellite"].dropna().astype(str).unique().tolist())
    satellite_filter = st.multiselect("Satellite", satellites, default=satellites)

if isinstance(date_range, tuple) and len(date_range) == 2:
    date_from, date_to = date_range
elif isinstance(date_range, date):
    date_from = date_to = date_range
else:
    date_from, date_to = start_date, end_date

filtered = filter_detections(
    data,
    pd.Timestamp(date_from),
    pd.Timestamp(date_to),
    confidence_filter,
    satellite_filter,
)

st.caption(
    f"Feed: {st.session_state.get('selected_source', 'VIIRS')} · "
    f"Observation dates: {start_date:%Y-%m-%d} to {end_date:%Y-%m-%d} · "
    f"{st.session_state.data_source_note}"
)

if filtered.empty:
    st.warning("No detections match the current filters. Adjust the sidebar filters.")
    st.stop()

high_confidence = int(filtered["is_high_confidence"].sum())
st.subheader("At a glance")
kpi1, kpi2, kpi3 = st.columns(3)
kpi1.metric("Active fire detections", f"{len(filtered):,}")
kpi2.metric("High confidence", f"{high_confidence:,}")
kpi3.metric(
    "Observation period",
    f"{filtered['acq_date'].min():%d %b} – {filtered['acq_date'].max():%d %b %Y}",
)

map_col, analysis_col = st.columns([1.3, 1])
with map_col:
    st.subheader("Detection locations")
    fire_map = detection_map(filtered, st.session_state.boundaries["ADM1"])
    st_folium(fire_map, height=540, use_container_width=True, returned_objects=[])
    st.caption(
        "Orange = high confidence; amber = other confidence. "
        "Markers are fire-pixel detections, not mapped fire perimeters."
    )

with analysis_col:
    st.subheader("Detection trend")
    cadence = st.radio("Aggregate by", ["Daily", "Weekly"], horizontal=True)
    trend = daily_counts(filtered, cadence.lower())
    st.plotly_chart(temporal_chart(trend, cadence), use_container_width=True)

    st.subheader("Detections by administrative region")
    regions = regional_counts(filtered)
    if regions.empty:
        st.info("Administrative region names are unavailable for this boundary dataset.")
    else:
        st.bar_chart(regions.set_index("region")["detections"], horizontal=True)

st.subheader("Filtered detections")
export = filtered.drop(columns=["geometry"], errors="ignore").to_csv(index=False).encode("utf-8")
st.download_button(
    "Download filtered data (CSV)",
    data=export,
    file_name="nepal_forestwatch_detections.csv",
    mime="text/csv",
)
display_columns = [
    column
    for column in (
        "acq_date",
        "acq_time",
        "latitude",
        "longitude",
        "confidence_label",
        "satellite",
        "frp",
        "region",
    )
    if column in filtered.columns
]
st.dataframe(filtered[display_columns], use_container_width=True, hide_index=True)

with st.expander("Sources, methods & scientific limitations"):
    st.markdown(
        """
        - **Fire detections:** [NASA FIRMS](https://firms.modaps.eosdis.nasa.gov/),
          VIIRS 375 m near-real-time active fire detections, retrieved through the FIRMS
          area API. The selected feed and retrieval window are shown above.
        - **Administrative boundaries:** [geoBoundaries](https://www.geoboundaries.org/),
          Nepal ADM0/ADM1 open boundary data. Regional counts use point-in-polygon assignment.
        - **Preprocessing:** invalid coordinates and rows missing essential acquisition
          fields are removed; duplicate records are dropped. Records are spatially filtered
          to Nepal before dashboard filters are applied.
        - **Confidence:** NASA's categorical `h`/`high` values and numeric confidence of
          at least 80 are counted as high confidence. Other values remain visible under
          the confidence filter.
        - **Limitations:** a VIIRS active-fire detection is a thermal anomaly observation,
          not a confirmed wildfire, fire perimeter, burned-area estimate, or measure of
          damage. Clouds, overpass timing, pixel size, false alarms, geolocation and
          near-real-time processing can affect detections. No detections does not prove
          there was no fire. Administrative counts depend on boundary vintage and
          point-in-polygon assignment.
        """
    )
