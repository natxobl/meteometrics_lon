import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st
from plotly.subplots import make_subplots


CITY_URLS = {
    "Madrid": "https://meteometrics.rlopez.org/clean-historical-data/MAD",
    "Londres": "https://meteometrics.rlopez.org/clean-historical-data/LON",
}
CITY_COLORS = {"Madrid": "#D62728", "Londres": "#1F77B4"}
MONTH_NAMES = {
    1: "Enero",
    2: "Febrero",
    3: "Marzo",
    4: "Abril",
    5: "Mayo",
    6: "Junio",
    7: "Julio",
    8: "Agosto",
    9: "Septiembre",
    10: "Octubre",
    11: "Noviembre",
    12: "Diciembre",
}
TEMPERATURE_COLUMNS = [
    "metrics.temperature.max",
    "metrics.temperature.avg",
    "metrics.temperature.min",
]


@st.cache_data(ttl=3600, show_spinner="Cargando datos meteorológicos...")
def load_city_data():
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
    required_columns = [
        "year",
        "month",
        *TEMPERATURE_COLUMNS,
        "metrics.temperature.unit",
        "metrics.precipitation.avg",
        "metrics.precipitation.unit",
    ]
    missing_columns = [column for column in required_columns if column not in df_total]
    if missing_columns:
        raise ValueError(
            f"Faltan columnas requeridas: {', '.join(missing_columns)}"
        )

    numeric_columns = [
        "year",
        "month",
        *TEMPERATURE_COLUMNS,
        "metrics.precipitation.avg",
    ]
    for column in numeric_columns:
        df_total[column] = pd.to_numeric(df_total[column], errors="coerce")

    if df_total[["year", "month"]].isna().any().any():
        raise ValueError("Hay registros sin un año o mes válido.")
    if not df_total["month"].between(1, 12).all():
        raise ValueError("La API devolvió meses fuera del rango 1-12.")

    df_total["year"] = df_total["year"].astype(int)
    df_total["month"] = df_total["month"].astype(int)

    # Homogeneizamos las unidades antes de comparar las dos ciudades.
    fahrenheit_rows = df_total["metrics.temperature.unit"].eq("F")
    df_total.loc[fahrenheit_rows, TEMPERATURE_COLUMNS] = (
        df_total.loc[fahrenheit_rows, TEMPERATURE_COLUMNS] - 32
    ) * (5 / 9)
    df_total.loc[fahrenheit_rows, "metrics.temperature.unit"] = "C"

    inches_rows = df_total["metrics.precipitation.unit"].eq("inches")
    df_total.loc[inches_rows, "metrics.precipitation.avg"] *= 25.4
    df_total.loc[inches_rows, "metrics.precipitation.unit"] = "mm"

    df_total["month_name"] = df_total["month"].map(MONTH_NAMES)
    df_total["date"] = pd.to_datetime(
        {"year": df_total["year"], "month": df_total["month"], "day": 1}
    )
    df_total["period_label"] = (
        df_total["month_name"] + " " + df_total["year"].astype(str)
    )
    df_total["thermal_range"] = (
        df_total["metrics.temperature.max"] - df_total["metrics.temperature.min"]
    )
    return df_total.sort_values(["city", "date"]).reset_index(drop=True)


st.set_page_config(page_title="Clima: Madrid y Londres", layout="wide")
st.title("Comparativa climática: Madrid y Londres")
st.caption(
    "Resumen de los últimos datos disponibles y perfiles históricos mensuales. "
    "Las temperaturas están en °C y la precipitación en mm."
)

try:
    df_total = load_city_data()
except (
    requests.exceptions.RequestException,
    ValueError,
    TypeError,
    KeyError,
    OSError,
) as error:
    st.error(f"No se pudieron cargar los datos meteorológicos: {error}")
    st.stop()

st.header("Resumen instantáneo")
latest_by_city = (
    df_total.sort_values(["year", "month"]).groupby("city", sort=False).tail(1)
)
summary_columns = st.columns(2)
for column, city in zip(summary_columns, CITY_URLS):
    latest = latest_by_city.loc[latest_by_city["city"] == city].iloc[0]
    with column:
        st.subheader(city)
        st.caption(f"Último registro: {latest['period_label']}")
        metric_columns = st.columns(3)
        metric_columns[0].metric(
            "Temperatura media", f"{latest['metrics.temperature.avg']:.1f} °C"
        )
        metric_columns[1].metric(
            "Máxima", f"{latest['metrics.temperature.max']:.1f} °C"
        )
        metric_columns[2].metric(
            "Precipitación media",
            f"{latest['metrics.precipitation.avg']:.1f} mm",
        )

st.header("Evolución de temperaturas")
st.markdown(
    "La línea muestra la temperatura media mensual y la banda representa el rango "
    "entre las temperaturas mínima y máxima."
)
evolution_fig = go.Figure()
for city, color in CITY_COLORS.items():
    city_data = df_total.loc[df_total["city"] == city].sort_values("date")
    fill_color = "rgba(214, 39, 40, 0.16)" if city == "Madrid" else "rgba(31, 119, 180, 0.16)"

    evolution_fig.add_trace(
        go.Scatter(
            x=city_data["date"],
            y=city_data["metrics.temperature.min"],
            mode="lines",
            line={"width": 0, "color": color},
            showlegend=False,
            customdata=city_data[["period_label"]],
            hovertemplate="%{customdata[0]}<br>Mínima: %{y:.1f} °C<extra>"
            + city
            + "</extra>",
        )
    )
    evolution_fig.add_trace(
        go.Scatter(
            x=city_data["date"],
            y=city_data["metrics.temperature.max"],
            mode="lines",
            line={"width": 1, "dash": "dot", "color": color},
            fill="tonexty",
            fillcolor=fill_color,
            name=f"{city}: rango mín.-máx.",
            customdata=city_data[["period_label"]],
            hovertemplate="%{customdata[0]}<br>Máxima: %{y:.1f} °C<extra>"
            + city
            + "</extra>",
        )
    )
    evolution_fig.add_trace(
        go.Scatter(
            x=city_data["date"],
            y=city_data["metrics.temperature.avg"],
            mode="lines",
            line={"width": 2.5, "color": color},
            name=f"{city}: media",
            customdata=city_data[["period_label"]],
            hovertemplate="%{customdata[0]}<br>Media: %{y:.1f} °C<extra>"
            + city
            + "</extra>",
        )
    )

evolution_fig.update_layout(
    template="plotly_white",
    height=520,
    hovermode="x unified",
    xaxis_title="Mes y año",
    yaxis_title="Temperatura (°C)",
    legend_title="Ciudad y rango",
    margin={"t": 30, "b": 30},
)
st.plotly_chart(evolution_fig, width="stretch")

city_statistics = df_total.groupby("city").agg(
    mean_temperature=("metrics.temperature.avg", "mean"),
    mean_range=("thermal_range", "mean"),
)
warmest_city = city_statistics["mean_temperature"].idxmax()
widest_range_city = city_statistics["mean_range"].idxmax()
st.markdown(
    f"**Interpretación:** En el periodo disponible, **{warmest_city}** tiene la "
    f"temperatura media mensual más alta "
    f"({city_statistics.loc[warmest_city, 'mean_temperature']:.1f} °C). "
    f"**{widest_range_city}** presenta también el mayor rango térmico medio "
    f"({city_statistics.loc[widest_range_city, 'mean_range']:.1f} °C entre máximas "
    "y mínimas), por lo que sus temperaturas mensuales muestran mayor amplitud."
)

st.header("Perfil climático mensual")
st.markdown(
    "Los radares resumen el promedio histórico de cada mes y permiten comparar "
    "temperatura media y precipitación manteniendo sus unidades en paneles separados."
)
monthly_profile = (
    df_total.groupby(["city", "month"], as_index=False)
    .agg(
        mean_temperature=("metrics.temperature.avg", "mean"),
        mean_precipitation=("metrics.precipitation.avg", "mean"),
    )
    .sort_values("month")
)
month_order = list(MONTH_NAMES.values())
radar_fig = make_subplots(
    rows=1,
    cols=2,
    specs=[[{"type": "polar"}, {"type": "polar"}]],
    subplot_titles=("Temperatura media (°C)", "Precipitación media (mm)"),
)
for city, color in CITY_COLORS.items():
    city_profile = (
        monthly_profile.loc[monthly_profile["city"] == city]
        .set_index("month")
        .reindex(range(1, 13))
    )
    month_labels = month_order + [month_order[0]]
    temperatures = city_profile["mean_temperature"].tolist()
    precipitation = city_profile["mean_precipitation"].tolist()
    radar_fig.add_trace(
        go.Scatterpolar(
            theta=month_labels,
            r=temperatures + [temperatures[0]],
            mode="lines+markers",
            fill="toself",
            line={"color": color},
            fillcolor="rgba(214, 39, 40, 0.10)"
            if city == "Madrid"
            else "rgba(31, 119, 180, 0.10)",
            name=city,
            legendgroup=city,
            showlegend=True,
            hovertemplate="%{theta}<br>Temperatura media: %{r:.1f} °C<extra>"
            + city
            + "</extra>",
        ),
        row=1,
        col=1,
    )
    radar_fig.add_trace(
        go.Scatterpolar(
            theta=month_labels,
            r=precipitation + [precipitation[0]],
            mode="lines+markers",
            fill="toself",
            line={"color": color},
            fillcolor="rgba(214, 39, 40, 0.10)"
            if city == "Madrid"
            else "rgba(31, 119, 180, 0.10)",
            name=city,
            legendgroup=city,
            showlegend=False,
            hovertemplate="%{theta}<br>Precipitación media: %{r:.1f} mm<extra>"
            + city
            + "</extra>",
        ),
        row=1,
        col=2,
    )

radar_fig.update_layout(
    template="plotly_white",
    height=580,
    legend_title="Ciudad",
    polar={"radialaxis": {"visible": True, "rangemode": "tozero"}},
    polar2={"radialaxis": {"visible": True, "rangemode": "tozero"}},
    margin={"t": 80, "b": 30},
)
st.plotly_chart(radar_fig, width="stretch")

profile_by_city_month = monthly_profile.set_index(["city", "month"])
temperature_peaks = {}
precipitation_peaks = {}
for city in CITY_URLS:
    city_profile = profile_by_city_month.loc[city]
    temperature_peaks[city] = MONTH_NAMES[
        int(city_profile["mean_temperature"].idxmax())
    ]
    precipitation_peaks[city] = MONTH_NAMES[
        int(city_profile["mean_precipitation"].idxmax())
    ]
st.markdown(
    "**Interpretación:** El mes con mayor temperatura media es "
    f"**{temperature_peaks['Madrid']}** en Madrid y "
    f"**{temperature_peaks['Londres']}** en Londres. La precipitación media alcanza "
    f"su máximo en **{precipitation_peaks['Madrid']}** en Madrid y "
    f"**{precipitation_peaks['Londres']}** en Londres. Estas formas describen el "
    "perfil mensual promedio del histórico disponible, no un año concreto."
)
