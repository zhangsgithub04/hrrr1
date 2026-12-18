from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from albany_hrrr_archive import (
    ALBANY, ANALYSIS_FILE, DAY, DEFAULT_PREDICTORS, FIELDS, FORECAST_FILE, FORECAST_LEADS, FORECAST_OPTIONS,
    MULTILEAD_TARGETS, PREDICTOR_OPTIONS, RADIUS_KM, collect, dictionary,
)

DATA = Path(__file__).resolve().parent / "data"
PRECIP_FILE = "albany_total_precipitation_2026-01-01.csv"

st.set_page_config(page_title="Albany HRRR | January 1, 2026", page_icon="🌨️", layout="wide")


@st.cache_data
def bundled_data():
    return (
        pd.read_csv(DATA / ANALYSIS_FILE),
        pd.read_csv(DATA / FORECAST_FILE),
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
        leads = st.multiselect("Forecast leads (hours)", FORECAST_LEADS, default=FORECAST_LEADS)
        with st.expander("Choose variables"):
            predictors = st.multiselect("Analysis predictors", PREDICTOR_OPTIONS,
                                        default=DEFAULT_PREDICTORS, format_func=field_label)
            targets = st.multiselect("Forecast variables", FORECAST_OPTIONS,
                                     default=MULTILEAD_TARGETS, format_func=field_label)
        submitted = st.form_submit_button("Fetch from NOAA", type="primary")
    st.caption("The bundled dataset loads on startup. A custom extraction takes longer when you select more leads and variables.")
    if st.button("Restore bundled Albany data"):
        st.session_state.pop("extraction", None)

if submitted:
    bar = st.progress(0, text="Finding the HRRR grid cells…")

    def update(done, total):
        bar.progress(done / total, text=f"Sampled {done} of {total} HRRR files")

    try:
        frames = collect(DAY, latitude, longitude, radius, tuple(predictors), tuple(targets), update, leads=leads)
        st.session_state.extraction = (*frames, (latitude, longitude), radius)
    except Exception as error:
        st.error(f"Archive extraction failed. {error}")
    finally:
        bar.empty()

if "extraction" in st.session_state:
    analysis, pairs, active_center, active_radius = st.session_state.extraction
    status = "Custom extraction"
elif (DATA / ANALYSIS_FILE).exists() and (DATA / FORECAST_FILE).exists():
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
active_leads = sorted(pairs.forecast_lead_hours.unique().tolist())
summary[2].metric("Forecast leads (h)", ", ".join(str(lead) for lead in active_leads))

explore, tables, precipitation, details = st.tabs(
    ["Hourly series", "Tables & downloads", "Daily precipitation", "Variables & source"]
)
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
    chart_leads = st.multiselect(
        "Forecast leads to plot", active_leads,
        default=sorted({active_leads[0], active_leads[-1]}),
        format_func=lambda lead: f"F{lead:02d}", disabled=f"y_{variable}" not in pairs,
    )
    analysis_series = analysis.loc[analysis.grid_id == grid_id]
    forecast_series = pairs.loc[(pairs.grid_id == grid_id) & pairs.forecast_lead_hours.isin(chart_leads)]
    plot_frames = []
    if variable in analysis_series:
        plot_frames.append(pd.DataFrame({
            "hour": analysis_series.valid_time_local.str[11:16],
            "value": analysis_series[variable],
            "series": "F00 analysis",
        }))
    forecast_column = f"y_{variable}"
    if forecast_column in forecast_series and not forecast_series.empty:
        plot_frames.append(pd.DataFrame({
            "hour": forecast_series.valid_time_local.str[11:16],
            "value": forecast_series[forecast_column],
            "series": forecast_series.forecast_lead_hours.map(lambda lead: f"F{lead:02d} forecast"),
        }))
    plot_data = pd.concat(plot_frames, ignore_index=True) if plot_frames else pd.DataFrame()
    if not plot_data.empty and plot_data.value.notna().any():
        unit = variables.loc[variable, "unit"]
        colors = {
            "F00 analysis": "#267a87", "F01 forecast": "#8d57bd", "F02 forecast": "#418541",
            "F03 forecast": "#c66d12", "F04 forecast": "#2362ba", "F05 forecast": "#c94c77",
            "F06 forecast": "#8b5633",
        }
        series = sorted(plot_data.series.unique())
        chart = alt.Chart(plot_data).mark_line(point=True).encode(
            x=alt.X("hour:O", title="Valid time (EST)", axis=alt.Axis(labelAngle=0, labelOverlap="greedy")),
            y=alt.Y("value:Q", title=f"{variables.loc[variable, 'description']} ({unit})",
                    scale=alt.Scale(zero=False)),
            color=alt.Color("series:N", title=None, scale=alt.Scale(
                domain=series, range=[colors[name] for name in series]
            )),
            tooltip=[alt.Tooltip("hour:O", title="Valid time (EST)"), "series:N",
                     alt.Tooltip("value:Q", title=unit, format=".3g")],
        ).properties(height=340)
        st.altair_chart(chart, width="stretch")
    else:
        st.info("Choose a forecast lead or a variable with data for this cell.")
    st.caption("Each line uses forecast valid time. F01 was initialized one hour earlier, and F06 six hours earlier.")

with tables:
    selected = st.radio("Dataset", ["Hourly analyses", "Paired predictors and forecasts"],
                        horizontal=True)
    if selected == "Hourly analyses":
        frame = analysis
        filename = ANALYSIS_FILE
        st.caption("F00 model analyses for 00:00–23:00 EST on January 1.")
    else:
        export_leads = st.multiselect("Forecast leads to include", active_leads, default=active_leads)
        frame = pairs.loc[pairs.forecast_lead_hours.isin(export_leads)]
        filename = FORECAST_FILE.removesuffix(".gz")
        st.caption("Each row contains F00 predictors (x_) and a forecast (y_) at the selected lead from the same run.")
    csv_download("Download CSV", frame, filename)
    st.dataframe(frame, hide_index=True, width="stretch")

with precipitation:
    st.caption("January 1, midnight to midnight EST · Bundled 15 km Albany area")
    daily_precip = pd.read_csv(DATA / PRECIP_FILE)
    nearest = daily_precip.iloc[0]
    st.metric("Liquid-equivalent precipitation at the nearest grid cell", f"{nearest.total_precip_mm:.3f} mm")
    st.markdown("Daily totals sum 24 F01 precipitation intervals. The final interval ends at midnight EST on January 2.")
    csv_download("Download daily precipitation CSV", daily_precip, PRECIP_FILE)
    st.dataframe(daily_precip, hide_index=True, width="stretch")

with details:
    st.markdown(
        "HRRR is NOAA’s approximately 3 km model. Each row represents one native grid cell "
        "and one valid hour, with one row per forecast lead in the paired table. "
        "Forecasts valid at midnight EST on January 1 use December 31 initializations. "
        "Forecast targets are HRRR model output. Station observations are needed for observed labels."
    )
    st.caption("One-hour fields cover the hour ending at valid time. Fields marked 'Since initialization' cover the full forecast lead. Blank values are missing.")
    definitions = variables.reset_index()
    definitions = definitions[definitions.column.isin(
        set(analysis.columns) | {column[2:] for column in pairs if column.startswith(("x_", "y_"))}
    )]
    csv_download("Download variable dictionary", definitions, "variables.csv")
    st.dataframe(definitions, hide_index=True, width="stretch")
    st.markdown("[NOAA HRRR archive on AWS](https://registry.opendata.aws/noaa-hrrr-pds/)")
