import pandas as pd
import requests


CITY_URLS = {
    "Madrid": "https://meteometrics.rlopez.org/clean-historical-data/MAD",
    "Londres": "https://meteometrics.rlopez.org/clean-historical-data/LON",
}

try:
    city_dataframes = []

    for city, url in CITY_URLS.items():
        response = requests.get(url, timeout=30)
        response.raise_for_status()
        raw_data = response.json()

        if not isinstance(raw_data, list) or not raw_data:
            raise ValueError(f"La API no devolvió datos válidos para {city}.")

        city_df = pd.json_normalize(raw_data)
        city_df["city"] = city
        city_dataframes.append(city_df)

    df_total = pd.concat(city_dataframes, ignore_index=True)

    # Convertimos de Fahrenheit a Celsius solo las filas que tienen esa unidad.
    temperature_columns = [
        "metrics.temperature.max",
        "metrics.temperature.avg",
        "metrics.temperature.min",
    ]
    fahrenheit_rows = df_total["metrics.temperature.unit"].eq("F")
    df_total.loc[fahrenheit_rows, temperature_columns] = (
        df_total.loc[fahrenheit_rows, temperature_columns] - 32
    ) * (5 / 9)
    df_total.loc[fahrenheit_rows, "metrics.temperature.unit"] = "C"

    # Un inch equivale a 25.4 mm; convertimos únicamente esas precipitaciones.
    inches_rows = df_total["metrics.precipitation.unit"].eq("inches")
    df_total.loc[inches_rows, "metrics.precipitation.avg"] *= 25.4
    df_total.loc[inches_rows, "metrics.precipitation.unit"] = "mm"

    # Ordenamos por calendario para acumular la lluvia mes a mes dentro del año.
    df_total = df_total.sort_values(
        ["city", "year", "month"], ignore_index=True
    )
    df_total["thermal_range"] = (
        df_total["metrics.temperature.max"] - df_total["metrics.temperature.min"]
    )
    df_total["cumulative_rain_year"] = df_total.groupby(["city", "year"])[
        "metrics.precipitation.avg"
    ].cumsum()

    # Con lluvia cero el cociente no está definido, por eso se devuelve NaN.
    monthly_rain = df_total["metrics.precipitation.avg"].where(
        df_total["metrics.precipitation.avg"].ne(0)
    )
    df_total["kpi.heat_stress_index"] = df_total["metrics.temperature.max"].div(
        monthly_rain
    )

    # El Z-score compara cada media mensual con el histórico de su ciudad.
    city_temperature = df_total.groupby("city")["metrics.temperature.avg"]
    city_mean = city_temperature.transform("mean")
    city_std = city_temperature.transform("std")
    df_total["kpi.temp_zscore"] = (
        df_total["metrics.temperature.avg"] - city_mean
    ).div(city_std.where(city_std.ne(0)))

    print(df_total)
    print(f"\nDataframe unificado: {len(df_total)} filas")
    print("Registros por ciudad:")
    print(df_total["city"].value_counts())

except (
    requests.exceptions.RequestException,
    ValueError,
    TypeError,
    OSError,
) as error:
    print(f"Error al obtener o unificar los datos: {error}")
