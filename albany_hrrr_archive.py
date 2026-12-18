"""Read indexed NOAA HRRR surface messages and sample the Albany grid."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
import re
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

ARCHIVE = "https://noaa-hrrr-bdp-pds.s3.amazonaws.com"
DAY = date(2026, 1, 1)
LOCAL = ZoneInfo("America/New_York")
ALBANY = (42.6526, -73.7562)
RADIUS_KM = 15.0
FORECAST_LEADS = (1, 2, 3, 4, 5, 6)
ANALYSIS_FILE = "albany_analysis_2026-01-01.csv"
FORECAST_FILE = "albany_forecast_pairs_1_to_6h_2026-01-01.csv.gz"


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    unit: str
    variable: str
    level: str
    period: str = "Instant"


FIELDS = {
    field.key: field for field in (
        Field("temp_2m_c", "2 m temperature", "°C", "TMP", "2 m above ground"),
        Field("dewpoint_2m_c", "2 m dew point", "°C", "DPT", "2 m above ground"),
        Field("rh_2m_pct", "2 m relative humidity", "%", "RH", "2 m above ground"),
        Field("specific_humidity_2m_kgkg", "2 m specific humidity", "kg/kg", "SPFH", "2 m above ground"),
        Field("potential_temp_2m_k", "2 m potential temperature", "K", "POT", "2 m above ground"),
        Field("u_wind_10m_ms", "10 m grid-relative U wind", "m/s", "UGRD", "10 m above ground"),
        Field("v_wind_10m_ms", "10 m grid-relative V wind", "m/s", "VGRD", "10 m above ground"),
        Field("u_wind_80m_ms", "80 m grid-relative U wind", "m/s", "UGRD", "80 m above ground"),
        Field("v_wind_80m_ms", "80 m grid-relative V wind", "m/s", "VGRD", "80 m above ground"),
        Field("gust_ms", "Surface wind gust", "m/s", "GUST", "surface"),
        Field("visibility_m", "Surface visibility", "m", "VIS", "surface"),
        Field("surface_pressure_hpa", "Surface pressure", "hPa", "PRES", "surface"),
        Field("mslp_hpa", "Mean sea-level pressure (MAPS)", "hPa", "MSLMA", "mean sea level"),
        Field("surface_temp_c", "Surface skin temperature", "°C", "TMP", "surface"),
        Field("terrain_height_m", "Model terrain height", "m", "HGT", "surface"),
        Field("snow_depth_m", "Snow depth on ground", "m", "SNOD", "surface"),
        Field("snow_water_mm", "Snowpack water equivalent", "mm", "WEASD", "surface"),
        Field("snow_cover_pct", "Snow cover", "%", "SNOWC", "surface"),
        Field("cloud_cover_pct", "Total cloud cover", "%", "TCDC", "entire atmosphere"),
        Field("low_cloud_pct", "Low cloud cover", "%", "LCDC", "low cloud layer"),
        Field("mid_cloud_pct", "Middle cloud cover", "%", "MCDC", "middle cloud layer"),
        Field("high_cloud_pct", "High cloud cover", "%", "HCDC", "high cloud layer"),
        Field("cloud_ceiling_m", "Cloud ceiling geopotential height", "gpm", "HGT", "cloud ceiling"),
        Field("precipitable_water_mm", "Column precipitable water", "mm", "PWAT", "entire atmosphere (considered as a single layer)"),
        Field("composite_reflectivity_dbz", "Composite reflectivity", "dBZ", "REFC", "entire atmosphere"),
        Field("shortwave_down_wm2", "Downward surface shortwave radiation", "W/m²", "DSWRF", "surface"),
        Field("longwave_down_wm2", "Downward surface longwave radiation", "W/m²", "DLWRF", "surface"),
        Field("boundary_layer_height_m", "Boundary-layer height", "m", "HPBL", "surface"),
        Field("cape_jkg", "Surface-based CAPE", "J/kg", "CAPE", "surface"),
        Field("cin_jkg", "Surface-based CIN", "J/kg", "CIN", "surface"),
        Field("temp_925mb_c", "925 hPa temperature", "°C", "TMP", "925 mb"),
        Field("temp_850mb_c", "850 hPa temperature", "°C", "TMP", "850 mb"),
        Field("temp_700mb_c", "700 hPa temperature", "°C", "TMP", "700 mb"),
        Field("temp_500mb_c", "500 hPa temperature", "°C", "TMP", "500 mb"),
        Field("dewpoint_925mb_c", "925 hPa dew point", "°C", "DPT", "925 mb"),
        Field("dewpoint_850mb_c", "850 hPa dew point", "°C", "DPT", "850 mb"),
        Field("u_wind_850mb_ms", "850 hPa grid-relative U wind", "m/s", "UGRD", "850 mb"),
        Field("v_wind_850mb_ms", "850 hPa grid-relative V wind", "m/s", "VGRD", "850 mb"),
        Field("height_500mb_m", "500 hPa geopotential height", "gpm", "HGT", "500 mb"),
        Field("precip_rate_mm_h", "Instantaneous precipitation rate", "mm/h", "PRATE", "surface"),
        Field("precip_1h_mm", "One-hour liquid-equivalent precipitation", "mm", "APCP", "surface", "Previous hour"),
        Field("snowfall_1h_m", "One-hour snowfall and graupel/sleet depth", "m", "ASNOW", "surface", "F01 only"),
        Field("snow_water_1h_mm", "One-hour snowfall water equivalent", "mm", "WEASD", "surface", "Previous hour"),
        Field("freezing_rain_1h_mm", "One-hour freezing rain accumulation", "mm", "FRZR", "surface", "F01 only"),
        Field("max_wind_10m_1h_ms", "One-hour maximum 10 m wind speed", "m/s", "WIND", "10 m above ground", "Previous hour"),
        Field("precip_since_init_mm", "Liquid-equivalent precipitation since initialization", "mm", "APCP", "surface", "Since initialization"),
        Field("snowfall_since_init_m", "Snowfall and graupel/sleet depth since initialization", "m", "ASNOW", "surface", "Since initialization"),
        Field("snow_water_since_init_mm", "Snowfall water equivalent since initialization", "mm", "WEASD", "surface", "Since initialization"),
        Field("freezing_rain_since_init_mm", "Freezing rain accumulation since initialization", "mm", "FRZR", "surface", "Since initialization"),
    )
}

PREDICTOR_OPTIONS = tuple(k for k, f in FIELDS.items() if f.period == "Instant" and k != "precip_rate_mm_h")
DEFAULT_PREDICTORS = PREDICTOR_OPTIONS
DEFAULT_TARGETS = (
    "temp_2m_c", "dewpoint_2m_c", "rh_2m_pct", "u_wind_10m_ms",
    "v_wind_10m_ms", "gust_ms", "visibility_m", "mslp_hpa",
    "cloud_cover_pct", "snow_depth_m", "precip_1h_mm", "snowfall_1h_m",
    "snow_water_1h_mm", "freezing_rain_1h_mm", "max_wind_10m_1h_ms",
)
FORECAST_OPTIONS = tuple(k for k, f in FIELDS.items() if f.period != "F01 only")
MULTILEAD_TARGETS = tuple(k for k in DEFAULT_TARGETS if k in FORECAST_OPTIONS) + (
    "precip_since_init_mm", "snowfall_since_init_m",
    "snow_water_since_init_mm", "freezing_rain_since_init_mm",
)


def session():
    client = requests.Session()
    retries = Retry(total=3, backoff_factor=0.5, status_forcelist=(429, 500, 502, 503, 504))
    client.mount("https://", HTTPAdapter(max_retries=retries))
    return client


def object_url(init, lead):
    return f"{ARCHIVE}/hrrr.{init:%Y%m%d}/conus/hrrr.t{init:%H}z.wrfsfcf{lead:02d}.grib2"


def inventory(client, url):
    response = client.get(f"{url}.idx", timeout=(10, 40))
    response.raise_for_status()
    entries = [line.split(":") for line in response.text.splitlines() if line.strip()]
    return [
        (int(entry[1]), int(entries[i + 1][1]) - 1 if i + 1 < len(entries) else None,
         *entry[3:6])
        for i, entry in enumerate(entries)
    ]


def download_range(client, url, start, end):
    for attempt in range(3):
        try:
            with client.get(url, headers={"Range": f"bytes={start}-{end if end is not None else ''}"},
                            timeout=(10, 45), stream=True) as response:
                response.raise_for_status()
                match = re.fullmatch(r"bytes (\d+)-(\d+)/\d+", response.headers.get("Content-Range", ""))
                if (response.status_code != 206 or match is None or int(match[1]) != start
                        or (end is not None and int(match[2]) != end)):
                    raise ValueError(f"Unexpected byte range for {url}")
                data = response.content
                if len(data) != int(match[2]) - start + 1:
                    raise ValueError(f"Incomplete byte range for {url}")
                return data
        except (requests.ConnectionError, requests.Timeout, requests.exceptions.ChunkedEncodingError):
            if attempt == 2:
                raise


def select_messages(entries, keys, lead):
    selected = []
    for key in keys:
        field = FIELDS[key]
        if field.period == "Instant":
            statistic = "anl" if lead == 0 else f"{lead} hour fcst"
        else:
            if lead == 0 or (field.period == "F01 only" and lead != 1):
                raise ValueError(f"{key} is unavailable at lead {lead} hours")
            start_hour = lead - 1 if field.period == "Previous hour" else 0
            ending = "max" if field.variable == "WIND" else "acc"
            statistic = f"{start_hour}-{lead} hour {ending} fcst"
        matches = [(first, last, key) for first, last, variable, level, stat in entries
                   if (variable, level, stat) == (field.variable, field.level, statistic)]
        if len(matches) != 1:
            raise ValueError(f"Expected one GRIB message for {key} ({statistic}), found {len(matches)}")
        selected.extend(matches)
    return sorted(selected)


def ranges(messages):
    """Bundle nearby selections into one HTTP request."""
    groups = []
    for message in messages:
        first, last, _ = message
        if (groups and first - groups[-1][-1][1] <= 131072
                and last is not None and last - groups[-1][0][0] < 12_000_000):
            groups[-1].append(message)
        else:
            groups.append([message])
    return groups


def grid_signature(codes, handle):
    return tuple(codes.codes_get(handle, key) for key in (
        "gridType", "Nx", "Ny", "latitudeOfFirstGridPoint", "longitudeOfFirstGridPoint",
        "Dx", "Dy", "Latin1", "Latin2", "LoV", "scanningMode",
    ))


def select_grid(init, latitude, longitude, radius_km):
    import eccodes as codes

    url = object_url(init, 0)
    with session() as client:
        start, end, _ = select_messages(inventory(client, url), ["temp_2m_c"], 0)[0]
        message = download_range(client, url, start, end)
    handle = codes.codes_new_from_message(message)
    try:
        lat = codes.codes_get_array(handle, "latitudes")
        lon = (codes.codes_get_array(handle, "longitudes") + 180) % 360 - 180
        a = (np.sin(np.deg2rad(lat - latitude) / 2) ** 2
             + np.cos(np.deg2rad(latitude)) * np.cos(np.deg2rad(lat))
             * np.sin(np.deg2rad(lon - longitude) / 2) ** 2)
        distance = 6371.0088 * 2 * np.arcsin(np.sqrt(np.clip(a, 0, 1)))
        indices = np.flatnonzero(distance <= radius_km)
        if not len(indices):
            raise ValueError("The radius contains no HRRR grid centers. Increase the radius.")
        grid = pd.DataFrame({
            "grid_id": indices, "latitude": lat[indices], "longitude": lon[indices],
            "distance_km": distance[indices],
        })
        return grid, grid_signature(codes, handle)
    finally:
        codes.codes_release(handle)


def extract(init, lead, keys, indices, signature):
    import eccodes as codes

    url = object_url(init, lead)
    data = {}
    with session() as client:
        selections = select_messages(inventory(client, url), keys, lead)
        for group in ranges(selections):
            offset = group[0][0]
            payload = download_range(client, url, offset, group[-1][1])
            for start, end, key in group:
                stop = None if end is None else end - offset + 1
                handle = codes.codes_new_from_message(payload[start - offset:stop])
                try:
                    if grid_signature(codes, handle) != signature:
                        raise ValueError(f"Grid differs for {key} in {url}")
                    codes.codes_set(handle, "missingValue", 1e30)
                    values = np.array(codes.codes_get_double_elements(handle, "values", indices))
                    values[values == 1e30] = np.nan
                    unit = FIELDS[key].unit
                    if unit == "°C":
                        values -= 273.15
                    elif unit == "hPa":
                        values /= 100
                    elif unit == "mm/h":
                        values *= 3600
                    data[key] = values
                finally:
                    codes.codes_release(handle)
    frame = pd.DataFrame(data, columns=list(keys))
    for elevation in ("10m", "80m", "850mb"):
        u, v = f"u_wind_{elevation}_ms", f"v_wind_{elevation}_ms"
        if u in frame and v in frame:
            frame[f"wind_speed_{elevation}_ms"] = np.hypot(frame[u], frame[v])
    return frame


def valid_hours(day=DAY):
    start = datetime.combine(day, time.min, tzinfo=LOCAL).astimezone(timezone.utc)
    stop = datetime.combine(day + timedelta(days=1), time.min, tzinfo=LOCAL).astimezone(timezone.utc)
    hour = timedelta(hours=1)
    return [start + h * hour for h in range((stop - start) // hour)]


def fetch_files(tasks, grid, signature, progress=None, workers=10):
    indices = grid["grid_id"].tolist()
    extracted = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(extract, init, lead, keys, indices, signature): (init, lead)
            for (init, lead), keys in tasks.items()
        }
        for future in as_completed(futures):
            init, lead = futures[future]
            try:
                extracted[init, lead] = future.result()
            except Exception as error:
                for pending in futures:
                    pending.cancel()
                raise RuntimeError(f"HRRR {init:%Y-%m-%d %H:%M} UTC F{lead:02d}: {error}") from error
            if progress:
                progress(len(extracted), len(tasks))
    return extracted


def timed_grid(grid, valid):
    return grid.assign(
        valid_time_local=valid.astimezone(LOCAL).isoformat(),
        valid_time_utc=valid.isoformat(),
    )


def paired_frame(grid, valid, init, lead, predictors, targets):
    return (
        timed_grid(grid, valid).assign(
            init_time_local=init.astimezone(LOCAL).isoformat(),
            init_time_utc=init.isoformat(),
            forecast_lead_hours=lead,
        )
        .join(predictors.add_prefix("x_"))
        .join(targets.add_prefix("y_"))
    )


def collect(day=DAY, latitude=ALBANY[0], longitude=ALBANY[1], radius_km=RADIUS_KM,
            predictors=DEFAULT_PREDICTORS, targets=None, progress=None, leads=(1,)):
    """Return hourly analyses and forecast pairs grouped by valid time and lead."""
    leads = tuple(sorted(set(leads)))
    if not leads or any(lead not in FORECAST_LEADS for lead in leads):
        raise ValueError("Choose at least one forecast lead from 1 to 6 hours.")
    if targets is None:
        targets = DEFAULT_TARGETS if leads == (1,) else MULTILEAD_TARGETS
    if not predictors or not targets:
        raise ValueError("Choose at least one predictor and forecast variable.")
    valid_times = valid_hours(day)
    grid, signature = select_grid(valid_times[0], latitude, longitude, radius_km)
    tasks = {(valid, 0): predictors for valid in valid_times}
    for valid in valid_times:
        for lead in leads:
            init = valid - timedelta(hours=lead)
            tasks[init, 0] = predictors
            tasks[init, lead] = targets
    extracted = fetch_files(tasks, grid, signature, progress)

    analysis_frames, pair_frames = [], []
    for valid in valid_times:
        analysis_frames.append(timed_grid(grid, valid).join(extracted[valid, 0]))
        for lead in leads:
            init = valid - timedelta(hours=lead)
            pair_frames.append(paired_frame(grid, valid, init, lead, extracted[init, 0], extracted[init, lead]))
    return pd.concat(analysis_frames, ignore_index=True), pd.concat(pair_frames, ignore_index=True)


def dictionary():
    rows = [
        (f.key, f.label, f.unit, f.variable, f.level, f.period)
        for f in FIELDS.values()
    ]
    rows.extend((f"wind_speed_{e}_ms", f"{e} wind speed (√(U² + V²))", "m/s", "Derived",
                 e, "Instant") for e in ("10m", "80m", "850mb"))
    return pd.DataFrame(rows, columns=["column", "description", "unit", "grib_code", "grib_level", "period"])


def main():
    dest = Path(__file__).resolve().parent / "data"
    dest.mkdir(exist_ok=True)
    analysis, pairs = collect(
        targets=MULTILEAD_TARGETS, leads=FORECAST_LEADS,
        progress=lambda n, total: print(f"{n}/{total} files sampled", flush=True),
    )
    analysis.to_csv(dest / ANALYSIS_FILE, index=False, float_format="%.8g")
    pairs.to_csv(dest / FORECAST_FILE, index=False, float_format="%.8g",
                 compression={"method": "gzip", "mtime": 0})
    dictionary().to_csv(dest / "variables.csv", index=False)
    print(f"{len(analysis):,} analysis rows, {len(pairs):,} paired rows")


if __name__ == "__main__":
    main()
