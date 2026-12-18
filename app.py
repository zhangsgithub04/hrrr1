from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from hrrr import (
    ALBANY, DAY, DEFAULT_PREDICTORS, DEFAULT_TARGETS, FIELDS,
    PREDICTOR_OPTIONS, RADIUS_KM, collect, dictionary,
)

DATA = Path(__file__).resolve().parent / "data"

st.set_page_config(page_title="Albany HRRR | January 1, 2026", page_icon="🌨️", layout="wide")


@st.cache_data
def bundled_data():
    return (
        pd.read_csv(DATA / "albany_analysis_2026-01-01.csv"),
        pd.read_csv(DATA / "albany_forecast_pairs_2026-01-01.csv"),
    )


def field_label(key):
    field = FIELDS[key]
    return f"{field.label} ({field.unit})"


def csv_download(label, frame, filename):
    st.download_button(label, frame.to_csv(index=False, float_format="%.8g"),
                       filename, "text/csv", on_click="ignore")


st.title("Albany hourly weather")
st.markdown("January 1, 2026 · NOAA HRRR · Eastern Standard Time")

with st.sidebar:
    st.header("Archive extraction")
    with st.form("extract"):
        latitude = st.number_input("Center latitude", min_value=41.0, max_value=44.0,
                                   value=ALBANY[0], step=0.001, format="%.4f")
        longitude = st.number_input("Center longitude", min_value=-76.0, max_value=-71.0,
                                    value=ALBANY[1], step=0.001, format="%.4f")
        radius = st.number_input("Radius (km)", min_value=3.0, max_value=50.0,
                                 value=RADIUS_KM, step=1.0)
        with st.expander("Choose variables"):
            predictors = st.multiselect("Analysis predictors", PREDICTOR_OPTIONS,
                                        default=DEFAULT_PREDICTORS, format_func=field_label)
            targets = st.multiselect("One-hour forecast variables", tuple(FIELDS),
                                     default=DEFAULT_TARGETS, format_func=field_label)
        submitted = st.form_submit_button("Fetch from NOAA", type="primary")
    st.caption("The bundled dataset loads on startup. A custom extraction may take several minutes.")
    if st.button("Restore bundled Albany data"):
        st.session_state.pop("extraction", None)

if submitted:
    bar = st.progress(0, text="Finding the HRRR grid cells…")

    def update(done, total):
        bar.progress(done / total, text=f"Sampled {done} of {total} HRRR files")

    try:
        frames = collect(DAY, latitude, longitude, radius, tuple(predictors), tuple(targets), update)
        st.session_state.extraction = (*frames, (latitude, longitude), radius)
    except Exception as error:
        st.error(f"Archive extraction failed. {error}")
    finally:
        bar.empty()

if "extraction" in st.session_state:
    analysis, pairs, active_center, active_radius = st.session_state.extraction
    status = "Custom extraction"
elif (DATA / "albany_analysis_2026-01-01.csv").exists() and (DATA / "albany_forecast_pairs_2026-01-01.csv").exists():
    analysis, pairs = bundled_data()
    active_center, active_radius = ALBANY, RADIUS_KM
    status = "Bundled Albany extraction"
else:
    st.info("Use Fetch from NOAA to create the January 1 extraction.")
    st.stop()

points = (
    analysis[["grid_id", "latitude", "longitude", "distance_km"]]
    .drop_duplicates().sort_values("distance_km").set_index("grid_id")
)
st.caption(f"{status} · {active_radius:g} km radius · "
           f"Center {active_center[0]:.4f}°, {active_center[1]:.4f}°")
summary = st.columns(3)
summary[0].metric("Local hours", pairs.valid_time_local.nunique())
summary[1].metric("HRRR grid cells", len(points))
summary[2].metric("Forecast lead", "1 hour")

explore, tables, details = st.tabs(["Hourly series", "Tables & downloads", "Variables & source"])
variables = dictionary().set_index("column")

with explore:
    controls = st.columns(2)

    def point_label(grid_id):
        row = points.loc[grid_id]
        return f"{row.latitude:.4f}°, {row.longitude:.4f}° · {row.distance_km:.1f} km"

    grid_id = controls[0].selectbox("Grid cell (nearest first)", points.index.tolist(), format_func=point_label)
    available = [key for key in variables.index if key in analysis or f"y_{key}" in pairs]
    variable = controls[1].selectbox("Weather variable", available,
                                     format_func=lambda key: variables.loc[key, "description"])
    analysis_series = analysis.loc[analysis.grid_id == grid_id]
    forecast_series = pairs.loc[pairs.grid_id == grid_id]
    plot_frames = []
    for frame, column, label in (
        (analysis_series, variable, "F00 analysis"),
        (forecast_series, f"y_{variable}", "F01 forecast"),
    ):
        if column in frame:
            plot_frames.append(pd.DataFrame({
                "hour": frame.valid_time_local.str[11:16],
                "value": frame[column],
                "series": label,
            }))
    plot_data = pd.concat(plot_frames, ignore_index=True)
    if plot_data.value.notna().any():
        unit = variables.loc[variable, "unit"]
        chart = alt.Chart(plot_data).mark_line(point=True).encode(
            x=alt.X("hour:O", title="Valid time (EST)", axis=alt.Axis(labelAngle=0, labelOverlap="greedy")),
            y=alt.Y("value:Q", title=f"{variables.loc[variable, 'description']} ({unit})",
                    scale=alt.Scale(zero=False)),
            color=alt.Color("series:N", title=None, scale=alt.Scale(
                domain=["F00 analysis", "F01 forecast"], range=["#267a87", "#8d57bd"]
            )),
            tooltip=[alt.Tooltip("hour:O", title="Valid time (EST)"), "series:N",
                     alt.Tooltip("value:Q", title=unit, format=".3g")],
        ).properties(height=340)
        st.altair_chart(chart, width="stretch")
    else:
        st.info("The archive has no values for this variable at the selected cell.")
    st.caption("The chart uses each series’ valid time. The forecast was initialized one hour earlier.")

with tables:
    selected = st.radio("Dataset", ["Hourly analyses", "Paired predictors and forecasts"],
                        horizontal=True)
    if selected == "Hourly analyses":
        frame = analysis
        filename = "albany_analysis_2026-01-01.csv"
        st.caption("F00 model analyses for 00:00–23:00 EST on January 1.")
    else:
        frame = pairs
        filename = "albany_forecast_pairs_2026-01-01.csv"
        st.caption("Each row contains F00 predictors (x_) and F01 model forecasts (y_) from the same run.")
    csv_download("Download CSV", frame, filename)
    st.dataframe(frame, hide_index=True, width="stretch")

with details:
    st.markdown(
        "HRRR is NOAA’s approximately 3 km model. Each row represents one native grid cell "
        "and one hour. The first paired forecast is valid at midnight EST on January 1 "
        "and uses the December 31, 23:00 EST initialization. "
        "Forecast targets are HRRR model output. Station observations are needed for observed labels."
    )
    st.caption("One-hour accumulations and maxima cover the hour ending at the valid time. Blank values are missing.")
    definitions = variables.reset_index()
    definitions = definitions[definitions.column.isin(
        set(analysis.columns) | {column[2:] for column in pairs if column.startswith(("x_", "y_"))}
    )]
    csv_download("Download variable dictionary", definitions, "variables.csv")
    st.dataframe(definitions, hide_index=True, width="stretch")
    st.markdown("[NOAA HRRR archive on AWS](https://registry.opendata.aws/noaa-hrrr-pds/)")
