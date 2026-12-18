# Albany hourly HRRR data

This Streamlit app opens with an extraction of NOAA HRRR data for January 1, 2026, in Albany, New York. The default area includes native HRRR grid-cell centers within 15 km of 42.6526° N, 73.7562° W. The model grid spacing is approximately 3 km.

## Run locally

Use Python 3.12 or newer. From the extracted app folder, run:

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

On Windows, activate the environment with `.venv\Scripts\activate`. The bundled tables work offline after dependencies are installed. Use **Fetch from NOAA** to change the area, leads, or fields. A fresh extraction downloads selected GRIB messages from the NOAA archive and can take several minutes. To rebuild the default hourly analyses and six-lead table from the archive, run `python hrrr.py`.

## Data files

- **albany_analysis_2026-01-01.csv** contains F00 model analyses valid from 00:00 through 23:00 EST on January 1, or 05:00 UTC on January 1 through 04:00 UTC on January 2.
- **albany_forecast_pairs_1_to_6h_2026-01-01.csv.gz** has the same 24 forecast valid hours at each lead from F01 through F06. It contains 11,520 rows, one per valid hour, grid cell, and lead. Columns beginning with `x_` hold predictors from the forecast initialization. Columns beginning with `y_` hold forecasts from that run. For example, the F06 forecast valid at midnight on January 1 was initialized at 18:00 EST on December 31. The app exports the selected leads as a regular CSV.
- **albany_forecast_pairs_2026-01-01.csv** is the original one-hour-only export.
- **albany_total_precipitation_2026-01-01.csv** has one midnight-to-midnight liquid-equivalent total per grid cell in millimeters and inches. It sums 24 one-hour forecasts and includes the interval ending at 00:00 EST on January 2.
- **variables.csv** defines the variable names, units, GRIB codes, levels and periods. The app also lets you select additional forecast variables for a fresh extraction.

The forecast targets are HRRR model estimates. For station-based verification or supervised learning against observed weather, join separately obtained observations by time and location. The file contains a single day, so it is suitable for inspecting the variables and prototyping an extraction.

Each data row identifies a native grid center with its coordinates, distance from the chosen center and a zero-based GRIB grid index. Temperatures use °C, except potential temperature in K. Pressures use hPa and liquid-equivalent accumulations use mm. Wind components follow the model grid axes. Wind speed is the magnitude of the two components. Fields such as `y_precip_1h_mm` cover the hour ending at the forecast valid time. Fields such as `y_precip_since_init_mm` accumulate from initialization through valid time. For F06 those fields cover one hour and six hours, respectively. Missing values are blank. Radar reflectivity retains the model's dBZ values, including below-detection values.

[NOAA HRRR archive on AWS](https://registry.opendata.aws/noaa-hrrr-pds/) · [HRRR GRIB index and byte ranges](https://herbie.readthedocs.io/en/2026.10.0/user_guide/tutorial/inventory.html)
# hrrr1
