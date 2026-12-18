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

On Windows, activate the environment with `.venv\Scripts\activate`. The bundled tables work offline after dependencies are installed. Use **Fetch from NOAA** to change the area or fields. A fresh extraction downloads selected GRIB messages from the NOAA archive and can take several minutes.

## Data files

- **albany_analysis_2026-01-01.csv** contains F00 model analyses valid from 00:00 through 23:00 EST on January 1, or 05:00 UTC on January 1 through 04:00 UTC on January 2.
- **albany_forecast_pairs_2026-01-01.csv** has the same 24 forecast valid hours. Columns beginning with `x_` hold F00 predictors at initialization. Columns beginning with `y_` hold the F01 forecast from that run. The first row for each grid cell uses the December 31, 23:00 EST initialization, one hour before the first forecast valid time.
- **variables.csv** defines the variable names, units, GRIB codes, levels and periods. The app also lets you select additional forecast variables for a fresh extraction.

The forecast targets are HRRR model estimates. For station-based verification or supervised learning against observed weather, join separately obtained observations by time and location. The file contains a single day, so it is suitable for inspecting the variables and prototyping an extraction.

Each data row identifies a native grid center with its coordinates, distance from the chosen center and a zero-based GRIB grid index. Temperatures use °C, except potential temperature in K. Pressures use hPa and liquid-equivalent accumulations use mm. Wind components follow the model grid axes. Wind speed is the magnitude of the two components. One-hour forecast accumulations and maxima cover the hour ending at the forecast valid time. Missing values are blank. Radar reflectivity retains the model's dBZ values, including below-detection values.

[NOAA HRRR archive on AWS](https://registry.opendata.aws/noaa-hrrr-pds/) · [HRRR GRIB index and byte ranges](https://herbie.readthedocs.io/en/2026.10.0/user_guide/tutorial/inventory.html)
# hrrr1
