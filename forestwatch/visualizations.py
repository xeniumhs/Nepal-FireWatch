"""Interactive map and Plotly chart builders."""

import folium
import plotly.express as px


def detection_map(data, adm1):
    """Build a Folium map with Nepal provinces and location-accurate fire markers."""
    center = [28.3, 84.0]
    map_view = folium.Map(
        location=center,
        zoom_start=6,
        tiles="OpenStreetMap",
        control_scale=True,
    )
    if not adm1.empty:
        folium.GeoJson(
            adm1.set_geometry(
                adm1.geometry.simplify(0.005, preserve_topology=True)
            ).to_json(),
            name="Administrative regions",
            style_function=lambda feature: {
                "color": "#64748b",
                "weight": 1,
                "fillOpacity": 0.02,
            },
            tooltip=folium.GeoJsonTooltip(
                fields=[
                    column
                    for column in ("shapeName", "shape_name", "name", "NAME_1")
                    if column in adm1.columns
                ][:1],
            )
            if any(column in adm1.columns for column in ("shapeName", "shape_name", "name", "NAME_1"))
            else None,
        ).add_to(map_view)

    marker_group = folium.FeatureGroup(name="VIIRS detections")
    for row in data.itertuples(index=False):
        popup = (
            f"Date: {row.acq_date:%Y-%m-%d}<br>"
            f"Satellite: {row.satellite}<br>"
            f"Confidence: {row.confidence_label}"
        )
        if hasattr(row, "frp") and row.frp == row.frp:
            popup += f"<br>FRP: {row.frp} MW"
        folium.CircleMarker(
            location=(row.latitude, row.longitude),
            radius=4,
            color="#d9480f" if row.is_high_confidence else "#e6a700",
            fill=True,
            fill_opacity=0.76,
            weight=1,
            popup=folium.Popup(popup, max_width=250),
        ).add_to(marker_group)
    marker_group.add_to(map_view)
    folium.LayerControl(collapsed=True).add_to(map_view)
    return map_view


def temporal_chart(counts, cadence):
    """Create a compact and readable time-series chart."""
    figure = px.bar(
        counts,
        x="date",
        y="detections",
        labels={"date": "Acquisition date", "detections": "Detections"},
        title=f"{cadence} active fire detections",
        color_discrete_sequence=["#d9480f"],
    )
    figure.update_layout(
        margin={"l": 8, "r": 8, "t": 48, "b": 8},
        height=275,
        showlegend=False,
    )
    return figure
