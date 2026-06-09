"""
app.py — Dashboard de Siniestros Viales
Proyecto LIDIA · Grupo 04 · UTEC ITR Norte
Uruguay · Brasil · España (2018–2025)
Modelo nuevo: gravedad {fatal | grave | leve | solo_danos} en tabla accidentes.
"""

import os
import pandas as pd
import streamlit as st
from pymongo import MongoClient
import psycopg2
from dotenv import load_dotenv

# Cargar .env desde la raíz del proyecto o desde /app/config/.env (servidor)
for _env_path in [
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"),
    "/app/config/.env",
    "/app/.env",
]:
    if os.path.exists(_env_path):
        load_dotenv(_env_path)
        break

# ── Credenciales desde variables de entorno (sin fallbacks con contraseñas) ─
PG_HOST = os.getenv("PG_HOST", "postgres")
PG_PORT = os.getenv("PG_PORT", "5432")
PG_USER = os.getenv("PG_USER", "dashboard_user")
PG_PASS = os.getenv("PG_PASSWORD")
PG_DB   = os.getenv("PG_DB", "siniestros_db")
DB_CONFIG = {"host": PG_HOST, "port": int(PG_PORT),
             "user": PG_USER, "password": PG_PASS, "dbname": PG_DB,
             "options": "-c max_parallel_workers_per_gather=0"}

MONGO_URI = os.getenv("MONGO_URI")
MONGO_DB  = os.getenv("MONGO_DB", "siniestros_nosql")

# ── Constantes ─────────────────────────────────────────────────────────────
POBLACION  = {"Uruguay": 3_499_451, "Brasil": 213_500_000, "España": 49_687_120}
GRAVEDADES = ["fatal", "grave", "leve", "solo_danos"]
COLORES    = ["#C00000", "#ED7D31", "#FFD700", "#70AD47"]  # fatal/grave/leve/solo_danos

st.set_page_config(page_title="Siniestros Viales — Grupo 04", page_icon="🚗", layout="wide")

# ── Helpers ────────────────────────────────────────────────────────────────
def query(sql, params=None):
    conn = psycopg2.connect(**DB_CONFIG)
    df = pd.read_sql(sql, conn, params=params)
    conn.close()
    return df

def tasa(df, col, nuevo):
    if "pais" in df.columns:
        df[nuevo] = df.apply(
            lambda r: round(r[col] / POBLACION.get(r["pais"], 1) * 100000, 2), axis=1)
    return df

# ── Sidebar ────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("## 🚗 Siniestros Viales")
    st.markdown("**Grupo 04 · LIDIA · UTEC ITR Norte**")
    st.markdown("Uruguay · Brasil · España (2018–2025)")
    st.divider()
    st.markdown("**Población de referencia:**")
    for p, n in POBLACION.items():
        st.markdown(f"- {p}: {n:,}")
    st.divider()
    pagina = st.radio("📊 Sección", [
        "🏠 Resumen General",
        "📈 Evolución Temporal",
        "🌍 Comparativa por País",
        "⚠️ Distribución de Gravedad",
        "🗺️ Distribución Geográfica",
        "🌤️ Análisis Climático",
        "🦠 Impacto COVID-19",
        "🗄️ Consulta MongoDB",
    ])
    st.divider()
    st.markdown("🇺🇾 UNASEV · 🇧🇷 RENAEST · 🇪🇸 DGT")

# ══════════════════════════════════════════════════════════════════════════
# PÁGINA 1 — RESUMEN GENERAL
# ══════════════════════════════════════════════════════════════════════════
if pagina == "🏠 Resumen General":
    st.title("🚗 Dashboard de Siniestros Viales")
    st.markdown("**Ecosistema de Datos Híbrido — Uruguay · Brasil · España (2018–2025)**")
    st.caption("Métricas comparativas expresadas como tasas por 100,000 habitantes")
    st.divider()

    try:
        df = query("""
            SELECT u.pais, COUNT(*) AS total,
                   COUNT(CASE WHEN a.gravedad = 'fatal' THEN 1 END) AS fatales,
                   COUNT(CASE WHEN a.gravedad IN ('grave','leve') THEN 1 END) AS con_victimas,
                   COUNT(CASE WHEN a.gravedad = 'solo_danos' THEN 1 END) AS sin_victimas
            FROM proyecto.accidentes a
            JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
            GROUP BY u.pais
        """)
        df = tasa(df, "total",   "siniestros_100k")
        df = tasa(df, "fatales", "fatales_100k")
        df["pct_fatal"]        = (df["fatales"]       / df["total"] * 100).round(2)
        df["pct_con_victimas"] = (df["con_victimas"]  / df["total"] * 100).round(2)
        df["pct_sin_victimas"] = (df["sin_victimas"]  / df["total"] * 100).round(2)

        total_g = int(df["total"].sum())
        fat_g   = int(df["fatales"].sum())
        pct_f   = round(fat_g / total_g * 100, 2)

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Total siniestros",    f"{total_g:,}")
        c2.metric("% Fatales (global)",  f"{pct_f}%")
        c3.metric("Max tasa siniestros", f"{df['siniestros_100k'].max():,.1f}/100k hab")
        c4.metric("Max tasa fatales",    f"{df['fatales_100k'].max():,.2f}/100k hab")

        st.divider()
        c1, c2 = st.columns(2)
        with c1:
            st.subheader("Tasa de siniestros / 100k hab.")
            st.bar_chart(df.set_index("pais")["siniestros_100k"])
        with c2:
            st.subheader("Tasa de fatales / 100k hab.")
            st.bar_chart(df.set_index("pais")["fatales_100k"])

        st.subheader("Distribución % por gravedad y país")
        st.bar_chart(
            df.set_index("pais")[["pct_fatal", "pct_con_victimas", "pct_sin_victimas"]],
            color=COLORES
        )

        st.divider()
        st.subheader("Distribución global por gravedad (%)")
        df_grav = query("""
            SELECT a.gravedad, COUNT(*) AS total
            FROM proyecto.accidentes a
            WHERE a.gravedad IS NOT NULL
            GROUP BY a.gravedad ORDER BY total DESC
        """)
        df_grav["pct"] = (df_grav["total"] / df_grav["total"].sum() * 100).round(1)
        st.bar_chart(df_grav.set_index("gravedad")["pct"])
        st.caption("Distribución global — Uruguay + Brasil + España")

        st.subheader("Resumen comparativo")
        st.dataframe(df[["pais","total","pct_fatal","pct_con_victimas","pct_sin_victimas",
                          "siniestros_100k","fatales_100k"]].rename(columns={
            "pais":"País","total":"Total","pct_fatal":"% Fatal",
            "pct_con_victimas":"% grave+leve","pct_sin_victimas":"% solo_danos",
            "siniestros_100k":"Siniestros/100k","fatales_100k":"Fatales/100k"
        }), use_container_width=True, hide_index=True)

    except Exception as e:
        st.error("Error cargando datos.")
        st.exception(e)

# ══════════════════════════════════════════════════════════════════════════
# PÁGINA 2 — EVOLUCIÓN TEMPORAL  (sin persona — sin cambios de modelo)
# ══════════════════════════════════════════════════════════════════════════
elif pagina == "📈 Evolución Temporal":
    st.title("📈 Evolución Temporal")
    st.caption("Tasas anuales por 100,000 habitantes y variación % interanual")
    st.divider()

    try:
        st.markdown("> ❓ **Q1:** ¿Cómo evolucionó la tasa de siniestros por año y país?")
        df_evol = query("""
            SELECT EXTRACT(YEAR FROM a.fecha)::int AS anio, u.pais, COUNT(*) AS total
            FROM proyecto.accidentes a
            JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
            WHERE EXTRACT(YEAR FROM a.fecha) BETWEEN 2018 AND 2025
            GROUP BY anio, u.pais ORDER BY anio, u.pais
        """)
        df_evol["tasa_100k"] = df_evol.apply(
            lambda r: round(r["total"] / POBLACION.get(r["pais"], 1) * 100000, 2), axis=1)
        st.line_chart(df_evol.pivot(index="anio", columns="pais", values="tasa_100k").fillna(0))
        st.divider()

        st.markdown("> ❓ **Q2:** Variación interanual (%) de siniestralidad global")
        df_var = query("""
            SELECT anio, total,
                   ROUND((total - LAG(total) OVER (ORDER BY anio))*100.0
                         / NULLIF(LAG(total) OVER (ORDER BY anio), 0), 2) AS variacion_pct
            FROM (
                SELECT EXTRACT(YEAR FROM fecha)::int AS anio, COUNT(*) AS total
                FROM proyecto.accidentes
                WHERE EXTRACT(YEAR FROM fecha) BETWEEN 2018 AND 2025
                GROUP BY anio
            ) t ORDER BY anio
        """)
        c1, c2 = st.columns(2)
        with c1:
            st.subheader("Variación interanual (%)")
            st.bar_chart(df_var.dropna().set_index("anio")["variacion_pct"])
        with c2:
            st.dataframe(df_var.rename(columns={"anio":"Año","total":"Total","variacion_pct":"Variación %"}),
                         use_container_width=True, hide_index=True)
        st.divider()

        st.markdown("> ❓ **Q5:** Estacionalidad mensual (% del total anual por país)")
        df_mes = query("""
            SELECT EXTRACT(MONTH FROM a.fecha)::int AS mes, u.pais, COUNT(*) AS total
            FROM proyecto.accidentes a
            JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
            GROUP BY mes, u.pais ORDER BY mes, u.pais
        """)
        totales_p = df_mes.groupby("pais")["total"].sum().to_dict()
        df_mes["pct"] = df_mes.apply(
            lambda r: round(r["total"] / totales_p[r["pais"]] * 100, 2), axis=1)
        st.line_chart(df_mes.pivot(index="mes", columns="pais", values="pct").fillna(0))
        st.caption("Eje Y: % del total anual de siniestros por país")
        st.divider()

        st.markdown("> ❓ **Impacto Pandemia:** Índice de disrupción (2020 vs Promedio 2018-2019)")
        df_pandemia = query("""
            WITH base AS (
                SELECT u.pais, COUNT(*)::numeric AS siniestros_base
                FROM proyecto.accidentes a JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
                WHERE EXTRACT(YEAR FROM a.fecha) IN (2018, 2019)
                GROUP BY u.pais
            ),
            pandemia AS (
                SELECT u.pais, COUNT(*)::numeric AS siniestros_2020
                FROM proyecto.accidentes a JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
                WHERE EXTRACT(YEAR FROM a.fecha) = 2020
                GROUP BY u.pais
            )
            SELECT b.pais,
                   ROUND(((p.siniestros_2020 / (b.siniestros_base / 2)) - 1) * 100, 2) AS indice_disrupcion_pct
            FROM base b JOIN pandemia p ON b.pais = p.pais
            ORDER BY indice_disrupcion_pct;
        """)

        # KPIs numéricos por país
        st.subheader("Índice de Disrupción por País")
        kpi_cols = st.columns(len(df_pandemia))
        for idx, row in df_pandemia.iterrows():
            kpi_cols[idx].metric(label=row['pais'], value=f"{row['indice_disrupcion_pct']}%")

        st.write("") # Espaciador visual

        c1, c2 = st.columns(2)
        with c1:
            st.subheader("Variación durante pandemia (%)")
            # Gráfico de barras horizontal
            st.bar_chart(df_pandemia.set_index("pais")["indice_disrupcion_pct"])
        with c2:
            st.dataframe(df_pandemia.rename(columns={"pais": "País", "indice_disrupcion_pct": "Índice Disrupción (%)"}),
                         use_container_width=True, hide_index=True)

    except Exception as e:
        st.error("Error cargando datos.")
        st.exception(e)

# ══════════════════════════════════════════════════════════════════════════
# PÁGINA 3 — COMPARATIVA POR PAÍS
# ══════════════════════════════════════════════════════════════════════════
elif pagina == "🌍 Comparativa por País":
    st.title("🌍 Comparativa entre Países")
    st.caption("Métricas normalizadas por población (tasas por 100,000 hab.)")
    st.divider()

    try:
        st.markdown("> ❓ **Q4:** ¿Qué país tiene mayor tasa de mortalidad vial?")
        df_mort = query("""
            SELECT u.pais, COUNT(*) AS total,
                   COUNT(CASE WHEN a.gravedad = 'fatal' THEN 1 END) AS fatales,
                   ROUND(COUNT(CASE WHEN a.gravedad='fatal' THEN 1 END)*100.0
                         /NULLIF(COUNT(*),0),3) AS pct_fatal
            FROM proyecto.accidentes a
            JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
            GROUP BY u.pais ORDER BY pct_fatal DESC
        """)
        df_mort = tasa(df_mort, "fatales", "fatales_100k")
        df_mort = tasa(df_mort, "total",   "siniestros_100k")
        c1, c2 = st.columns(2)
        with c1:
            st.subheader("% Fatal por país")
            st.bar_chart(df_mort.set_index("pais")["pct_fatal"])
        with c2:
            st.subheader("Fatales / 100k hab.")
            st.bar_chart(df_mort.set_index("pais")["fatales_100k"])
        st.dataframe(df_mort[["pais","total","fatales","pct_fatal","siniestros_100k","fatales_100k"]].rename(columns={
            "pais":"País","total":"Total","fatales":"Fatales",
            "pct_fatal":"% Fatal","siniestros_100k":"Siniestros/100k","fatales_100k":"Fatales/100k"
        }), use_container_width=True, hide_index=True)
        st.divider()

        st.markdown("> ❓ **Q2:** Evolución del % de fatales por año y país")
        df_anual = query("""
            SELECT EXTRACT(YEAR FROM a.fecha)::int AS anio, u.pais,
                   ROUND(COUNT(CASE WHEN a.gravedad='fatal' THEN 1 END)*100.0
                         /NULLIF(COUNT(*),0),3) AS pct_fatal
            FROM proyecto.accidentes a
            JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
            WHERE EXTRACT(YEAR FROM a.fecha) BETWEEN 2018 AND 2025
            GROUP BY anio, u.pais ORDER BY anio, u.pais
        """)
        st.line_chart(df_anual.pivot(index="anio", columns="pais", values="pct_fatal").fillna(0))
        st.caption("Eje Y: % fatales / total por año y país")
        st.divider()

        st.markdown("> ❓ **Q4:** ¿En qué día de la semana ocurre el mayor % de siniestros?")
        df_dia = query("""
            SELECT TO_CHAR(a.fecha,'Dy') AS dia,
                   EXTRACT(DOW FROM a.fecha)::int AS num_dia,
                   u.pais, COUNT(*) AS total
            FROM proyecto.accidentes a
            JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
            GROUP BY dia, num_dia, u.pais ORDER BY num_dia, u.pais
        """)
        totales_p = df_dia.groupby("pais")["total"].sum().to_dict()
        df_dia["pct"] = df_dia.apply(
            lambda r: round(r["total"] / totales_p[r["pais"]] * 100, 2), axis=1)
        st.bar_chart(df_dia.pivot_table(index="dia", columns="pais", values="pct", aggfunc="sum").fillna(0))
        st.caption("Eje Y: % del total de siniestros por país")

    except Exception as e:
        st.error("Error cargando datos.")
        st.exception(e)

# ══════════════════════════════════════════════════════════════════════════
# PÁGINA 4 — DISTRIBUCIÓN DE GRAVEDAD
# ══════════════════════════════════════════════════════════════════════════
elif pagina == "⚠️ Distribución de Gravedad":
    st.title("⚠️ Distribución de Gravedad")
    st.caption("Vocabulario controlado: fatal | grave | leve | solo_danos")
    st.divider()

    try:
        st.markdown("> ❓ **Q2:** Distribución % de gravedad por país")
        df_res = query("""
            SELECT u.pais, a.gravedad, COUNT(*) AS total
            FROM proyecto.accidentes a
            JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
            WHERE a.gravedad IS NOT NULL
            GROUP BY u.pais, a.gravedad ORDER BY u.pais, total DESC
        """)
        totales = df_res.groupby("pais")["total"].sum().to_dict()
        df_res["pct"] = df_res.apply(
            lambda r: round(r["total"] / totales[r["pais"]] * 100, 2), axis=1)
        df_piv = df_res.pivot_table(index="pais", columns="gravedad", values="pct", aggfunc="sum").fillna(0)
        cols_ord = [c for c in GRAVEDADES if c in df_piv.columns]
        st.bar_chart(df_piv[cols_ord], color=COLORES[:len(cols_ord)])
        st.caption("Eje Y: % sobre el total de siniestros por país")
        st.dataframe(df_piv[cols_ord].round(2), use_container_width=True)
        st.divider()

        st.markdown("> ❓ **Q3:** % de siniestros fatales por franja horaria")
        df_hora = query("""
            SELECT u.pais,
                   EXTRACT(HOUR FROM a.hora)::int AS hora,
                   COUNT(*) AS total,
                   ROUND(COUNT(CASE WHEN a.gravedad='fatal' THEN 1 END)*100.0
                         /NULLIF(COUNT(*),0),2) AS pct_fatal
            FROM proyecto.accidentes a
            JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
            WHERE a.hora IS NOT NULL
            GROUP BY u.pais, hora ORDER BY u.pais, hora
        """)
        pais_sel = st.selectbox("País", ["Uruguay","Brasil","España"], key="pais_hora")
        df_h = df_hora[df_hora["pais"] == pais_sel].copy()
        df_h["pct_total"] = (df_h["total"] / df_h["total"].sum() * 100).round(2)
        c1, c2 = st.columns(2)
        with c1:
            st.subheader(f"% siniestros por hora — {pais_sel}")
            st.bar_chart(df_h.set_index("hora")["pct_total"])
        with c2:
            st.subheader(f"% fatales por hora — {pais_sel}")
            st.bar_chart(df_h.set_index("hora")["pct_fatal"], color=["#C00000"])
        st.divider()

        st.markdown("> ❓ **Q4:** % de siniestros y fatales por día de semana")
        df_dia = query("""
            SELECT u.pais, TO_CHAR(a.fecha,'Dy') AS dia,
                   EXTRACT(DOW FROM a.fecha)::int AS num_dia,
                   COUNT(*) AS total,
                   ROUND(COUNT(CASE WHEN a.gravedad='fatal' THEN 1 END)*100.0
                         /NULLIF(COUNT(*),0),2) AS pct_fatal
            FROM proyecto.accidentes a
            JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
            GROUP BY u.pais, dia, num_dia ORDER BY u.pais, num_dia
        """)
        totales_d = df_dia.groupby("pais")["total"].sum().to_dict()
        df_dia["pct_total"] = df_dia.apply(
            lambda r: round(r["total"] / totales_d[r["pais"]] * 100, 2), axis=1)
        c1, c2 = st.columns(2)
        with c1:
            st.subheader("% siniestros por día y país")
            st.bar_chart(df_dia.pivot_table(
                index="dia", columns="pais", values="pct_total", aggfunc="sum").fillna(0))
        with c2:
            st.subheader("% fatales por día y país")
            st.bar_chart(df_dia.pivot_table(
                index="dia", columns="pais", values="pct_fatal", aggfunc="mean").fillna(0),
                color=["#C00000"])

    except Exception as e:
        st.error("Error cargando datos.")
        st.exception(e)

# ══════════════════════════════════════════════════════════════════════════
# PÁGINA 5 — DISTRIBUCIÓN GEOGRÁFICA
# ══════════════════════════════════════════════════════════════════════════
elif pagina == "🗺️ Distribución Geográfica":
    st.title("🗺️ Distribución Geográfica")
    st.caption("% de siniestros y fatales por región sobre el total del país")
    st.divider()

    try:
        import pydeck as pdk

        st.markdown("> ❓ **Q6:** Top regiones con más siniestros fatales")
        col1, col2 = st.columns([2, 1])
        with col1:
            pais_geo = st.selectbox("País", ["Uruguay", "Brasil", "España"])
        with col2:
            anio_geo = st.selectbox("Año", list(range(2025, 2017, -1)))

        df_region = query("""
            SELECT u.region,
                   COUNT(*) AS total,
                   COUNT(CASE WHEN a.gravedad='fatal' THEN 1 END) AS fatales,
                   ROUND(COUNT(*)*100.0 / SUM(COUNT(*)) OVER(), 2) AS pct_total,
                   ROUND(COUNT(CASE WHEN a.gravedad='fatal' THEN 1 END)*100.0
                         /NULLIF(COUNT(*),0),2) AS pct_fatal
            FROM proyecto.accidentes a
            JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
            WHERE u.pais = %(pais)s AND u.region IS NOT NULL
            GROUP BY u.region ORDER BY total DESC LIMIT 20
        """, params={"pais": pais_geo})

        c1, c2 = st.columns(2)
        with c1:
            st.subheader("% del total de siniestros")
            st.bar_chart(df_region.set_index("region")["pct_total"])
        with c2:
            st.subheader("% fatal por región")
            st.bar_chart(df_region.set_index("region")["pct_fatal"])
        st.dataframe(df_region.rename(columns={
            "region":"Región","total":"Total","fatales":"Fatales",
            "pct_total":"% del total","pct_fatal":"% Fatal"
        }), use_container_width=True, hide_index=True)

        st.divider()
        st.subheader("Mapa de siniestros")

        COLOR_MAP = {
            "fatal":      [192, 0,   0,   200],
            "grave":      [237, 125, 49,  200],
            "leve":       [255, 215, 0,   200],
            "solo_danos": [112, 173, 71,  200],
        }
        df_mapa = query("""
            SELECT a.latitud, a.longitud, a.gravedad
            FROM proyecto.accidentes a
            JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
            WHERE u.pais = %(pais)s
              AND EXTRACT(YEAR FROM a.fecha) = %(anio)s
              AND a.latitud IS NOT NULL AND a.longitud IS NOT NULL
              AND a.latitud BETWEEN -60 AND 60
              AND a.longitud BETWEEN -90 AND 20
        """, params={"pais": pais_geo, "anio": anio_geo})

        st.caption(f"Mostrando {len(df_mapa):,} siniestros de {pais_geo} en {anio_geo}")
        df_mapa["color"] = df_mapa["gravedad"].apply(
            lambda v: COLOR_MAP.get(v, [46, 117, 182, 180]))
        df_mapa = df_mapa.rename(columns={"latitud": "lat", "longitud": "lon"})

        centros = {
            "Uruguay": {"lat": -32.5, "lon": -56.0, "zoom": 6},
            "Brasil":  {"lat": -15.0, "lon": -50.0, "zoom": 4},
            "España":  {"lat":  40.0, "lon":  -3.5, "zoom": 5},
        }
        centro = centros.get(pais_geo, centros["Uruguay"])
        st.pydeck_chart(pdk.Deck(
            layers=[pdk.Layer("ScatterplotLayer", data=df_mapa,
                get_position="[lon, lat]", get_color="color",
                get_radius=3000, pickable=True, opacity=0.8)],
            initial_view_state=pdk.ViewState(
                latitude=centro["lat"], longitude=centro["lon"],
                zoom=centro["zoom"], pitch=0),
            tooltip={"text": "Gravedad: {gravedad}"},
            map_style="road",
        ))
        st.markdown("**Leyenda:** 🔴 fatal  🟠 grave  🟡 leve  🟢 solo_danos  🔵 Sin datos")

    except Exception as e:
        st.error("Error cargando mapa.")
        st.exception(e)

# ══════════════════════════════════════════════════════════════════════════
# PÁGINA 6 — ANÁLISIS CLIMÁTICO
# ══════════════════════════════════════════════════════════════════════════
elif pagina == "🌤️ Análisis Climático":
    st.title("🌤️ Análisis Climático y Siniestralidad")
    st.caption("% de fatales según condición climática — Q8")
    st.divider()

    try:
        df_cob = query("""
            SELECT u.pais, COUNT(*) AS total,
                   COUNT(a.id_clima) AS con_clima,
                   ROUND(COUNT(a.id_clima)*100.0/COUNT(*),1) AS pct
            FROM proyecto.accidentes a
            JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
            GROUP BY u.pais ORDER BY u.pais
        """)
        st.subheader("Cobertura de datos climáticos")
        st.dataframe(df_cob.rename(columns={
            "pais":"País","total":"Total","con_clima":"Con clima","pct":"Cobertura %"
        }), use_container_width=True, hide_index=True)
        st.divider()

        st.markdown("> ❓ **Q8:** ¿La lluvia incrementa el % de fatales?")
        df_lluvia = query("""
            SELECT u.pais,
                   CASE WHEN c.precipitacion_mm > 0 THEN 'Con lluvia' ELSE 'Sin lluvia' END AS condicion,
                   COUNT(*) AS total,
                   ROUND(COUNT(CASE WHEN a.gravedad='fatal' THEN 1 END)*100.0
                         /NULLIF(COUNT(*),0),2) AS pct_fatal
            FROM proyecto.accidentes a
            JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
            JOIN proyecto.condicion_climatica c ON a.id_clima = c.id_clima
            GROUP BY u.pais, condicion ORDER BY u.pais, condicion
        """)
        st.subheader("% Fatal: Con lluvia vs Sin lluvia")
        st.bar_chart(df_lluvia.pivot_table(
            index="pais", columns="condicion", values="pct_fatal").fillna(0))
        st.divider()

        pais_clima = st.selectbox("País", ["España","Brasil","Uruguay"], key="pais_clima")
        df_est = query("""
            SELECT c.estado_climatico, COUNT(*) AS total,
                   ROUND(COUNT(*)*100.0/SUM(COUNT(*)) OVER(),2) AS pct_siniestros,
                   ROUND(COUNT(CASE WHEN a.gravedad='fatal' THEN 1 END)*100.0
                         /NULLIF(COUNT(*),0),2) AS pct_fatal
            FROM proyecto.accidentes a
            JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
            JOIN proyecto.condicion_climatica c ON a.id_clima = c.id_clima
            WHERE u.pais = %(pais)s
            GROUP BY c.estado_climatico ORDER BY total DESC LIMIT 10
        """, params={"pais": pais_clima})
        c1, c2 = st.columns(2)
        with c1:
            st.subheader(f"% siniestros por clima — {pais_clima}")
            st.bar_chart(df_est.set_index("estado_climatico")["pct_siniestros"])
        with c2:
            st.subheader(f"% fatal por clima — {pais_clima}")
            st.bar_chart(df_est.set_index("estado_climatico")["pct_fatal"])
        st.divider()

        df_pob = query("""
            SELECT u.pais, COUNT(*) AS total,
                   COUNT(CASE WHEN a.gravedad='fatal' THEN 1 END) AS fatales
            FROM proyecto.accidentes a
            JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
            GROUP BY u.pais
        """)
        df_pob["poblacion"]       = df_pob["pais"].map(POBLACION)
        df_pob["siniestros_100k"] = (df_pob["total"]   / df_pob["poblacion"] * 100000).round(1)
        df_pob["fatales_100k"]    = (df_pob["fatales"] / df_pob["poblacion"] * 100000).round(2)
        df_pob["pct_fatal"]       = (df_pob["fatales"] / df_pob["total"]     * 100).round(2)
        c1, c2, c3 = st.columns(3)
        with c1:
            st.subheader("Siniestros / 100k hab.")
            st.bar_chart(df_pob.set_index("pais")["siniestros_100k"])
        with c2:
            st.subheader("Fatales / 100k hab.")
            st.bar_chart(df_pob.set_index("pais")["fatales_100k"])
        with c3:
            st.subheader("% Fatal global")
            st.bar_chart(df_pob.set_index("pais")["pct_fatal"])

    except Exception as e:
        st.error("Error cargando datos climáticos.")
        st.exception(e)

# ══════════════════════════════════════════════════════════════════════════
# PÁGINA 7 — IMPACTO COVID-19  (Q10)
# ══════════════════════════════════════════════════════════════════════════
elif pagina == "🦠 Impacto COVID-19":
    import plotly.graph_objects as go

    st.title("🦠 Impacto COVID-19 en la Siniestralidad Vial")
    st.markdown("> ❓ **Q10:** ¿Cómo afectó la pandemia el volumen y la gravedad de siniestros? (baseline 2018–2019)")
    st.divider()

    try:
        # ── 1. Volumen anual por país ──────────────────────────────────────
        df_anual = query("""
            SELECT EXTRACT(YEAR FROM a.fecha)::int AS anio, u.pais, COUNT(*) AS total
            FROM proyecto.accidentes a
            JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
            WHERE EXTRACT(YEAR FROM a.fecha) BETWEEN 2018 AND 2024
            GROUP BY anio, u.pais ORDER BY anio, u.pais
        """)
        df_anual["tasa_100k"] = df_anual.apply(
            lambda r: round(r["total"] / POBLACION.get(r["pais"], 1) * 100000, 2), axis=1)
        df_pivot = df_anual.pivot(index="anio", columns="pais", values="tasa_100k").fillna(0)

        COLORES_PAIS = {"Uruguay": "#2E75B6", "Brasil": "#70AD47", "España": "#ED7D31"}

        st.subheader("Tasa de siniestros / 100k hab. por año")
        st.caption("Zona sombreada: período COVID-19 (2020–2022)")
        fig1 = go.Figure()
        for pais in df_pivot.columns:
            fig1.add_trace(go.Scatter(
                x=df_pivot.index, y=df_pivot[pais],
                mode="lines+markers", name=pais,
                line=dict(color=COLORES_PAIS.get(pais, "#999"), width=2.5),
                marker=dict(size=7)
            ))
        fig1.add_vrect(x0=2019.5, x1=2022.5,
                       fillcolor="lightgrey", opacity=0.3, layer="below", line_width=0,
                       annotation_text="COVID-19", annotation_position="top left",
                       annotation_font_size=12)
        fig1.update_layout(
            xaxis_title="Año", yaxis_title="Siniestros / 100k hab.",
            legend_title="País", height=400,
            xaxis=dict(tickmode="linear", dtick=1)
        )
        st.plotly_chart(fig1, use_container_width=True)
        st.divider()

        # ── 2. Índice de disrupción anual vs baseline 2018–2019 ───────────
        st.subheader("Índice de disrupción anual vs. baseline 2018–2019 (%)")
        st.caption("Negativo = menos siniestros que el promedio 2018–2019 · Positivo = más")
        df_dis = query("""
            WITH base AS (
                SELECT u.pais, COUNT(*)::numeric / 2 AS promedio_base
                FROM proyecto.accidentes a
                JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
                WHERE EXTRACT(YEAR FROM a.fecha) IN (2018, 2019)
                GROUP BY u.pais
            ),
            anual AS (
                SELECT u.pais, EXTRACT(YEAR FROM a.fecha)::int AS anio, COUNT(*)::numeric AS total
                FROM proyecto.accidentes a
                JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
                WHERE EXTRACT(YEAR FROM a.fecha) BETWEEN 2020 AND 2024
                GROUP BY u.pais, anio
            )
            SELECT a.pais, a.anio,
                   ROUND((a.total / b.promedio_base - 1) * 100, 2) AS indice_pct
            FROM anual a JOIN base b ON a.pais = b.pais
            ORDER BY a.pais, a.anio
        """)
        df_dis_piv = df_dis.pivot(index="anio", columns="pais", values="indice_pct").fillna(0)
        fig2 = go.Figure()
        for pais in df_dis_piv.columns:
            fig2.add_trace(go.Bar(
                x=df_dis_piv.index.astype(str), y=df_dis_piv[pais],
                name=pais, marker_color=COLORES_PAIS.get(pais, "#999")
            ))
        fig2.add_hline(y=0, line_dash="dash", line_color="black", line_width=1)
        fig2.update_layout(
            barmode="group",
            xaxis_title="Año", yaxis_title="Variación vs. baseline (%)",
            legend_title="País", height=380
        )
        st.plotly_chart(fig2, use_container_width=True)
        st.dataframe(
            df_dis.rename(columns={"pais": "País", "anio": "Año", "indice_pct": "Índice disrupción (%)"}),
            use_container_width=True, hide_index=True
        )
        st.divider()

        # ── 3. Composición de gravedad por período ────────────────────────
        st.subheader("Distribución de gravedad por período")
        st.caption("Pre-COVID (2018–2019) · Durante COVID (2020–2022) · Post-COVID (2023–2024)")
        df_grav = query("""
            SELECT u.pais,
                   CASE
                       WHEN EXTRACT(YEAR FROM a.fecha) BETWEEN 2018 AND 2019 THEN 'Pre-COVID'
                       WHEN EXTRACT(YEAR FROM a.fecha) BETWEEN 2020 AND 2022 THEN 'Durante COVID'
                       WHEN EXTRACT(YEAR FROM a.fecha) BETWEEN 2023 AND 2024 THEN 'Post-COVID'
                   END AS periodo,
                   a.gravedad,
                   COUNT(*) AS total
            FROM proyecto.accidentes a
            JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
            WHERE EXTRACT(YEAR FROM a.fecha) BETWEEN 2018 AND 2024
              AND a.gravedad IS NOT NULL
            GROUP BY u.pais, periodo, a.gravedad
        """)
        totales_pp = df_grav.groupby(["pais", "periodo"])["total"].sum().reset_index()
        totales_pp.columns = ["pais", "periodo", "tot_periodo"]
        df_grav = df_grav.merge(totales_pp, on=["pais", "periodo"])
        df_grav["pct"] = (df_grav["total"] / df_grav["tot_periodo"] * 100).round(2)

        PERIODO_ORDER = ["Pre-COVID", "Durante COVID", "Post-COVID"]
        COLOR_GRAV = {"fatal": "#C00000", "grave": "#ED7D31", "leve": "#FFD700", "solo_danos": "#70AD47"}

        pais_q10 = st.selectbox("País", ["Uruguay", "Brasil", "España"], key="pais_q10")
        df_gp = df_grav[df_grav["pais"] == pais_q10].copy()

        fig3 = go.Figure()
        for grav in GRAVEDADES:
            df_g = df_gp[df_gp["gravedad"] == grav].set_index("periodo").reindex(PERIODO_ORDER)
            fig3.add_trace(go.Bar(
                x=PERIODO_ORDER, y=df_g["pct"].values,
                name=grav, marker_color=COLOR_GRAV.get(grav, "#999")
            ))
        fig3.update_layout(
            barmode="stack",
            xaxis_title="Período", yaxis_title="% siniestros",
            legend_title="Gravedad", height=380
        )
        st.plotly_chart(fig3, use_container_width=True)
        st.dataframe(
            df_gp[["periodo", "gravedad", "pct"]].rename(
                columns={"periodo": "Período", "gravedad": "Gravedad", "pct": "%"}
            ).sort_values(["Período", "Gravedad"]),
            use_container_width=True, hide_index=True
        )

    except Exception as e:
        st.error("Error cargando datos Q10.")
        st.exception(e)

# ══════════════════════════════════════════════════════════════════════════
# PÁGINA 8 — CONSULTA MONGODB
# ══════════════════════════════════════════════════════════════════════════
elif pagina == "🗄️ Consulta MongoDB":
    st.title("🗄️ Consulta NoSQL — MongoDB")
    st.caption("Distribución porcentual usando agregación MongoDB · Q9")
    st.divider()

    try:
        client = MongoClient(MONGO_URI)
        db = client[MONGO_DB]

        total_mongo = db["accidentes"].count_documents({})
        st.metric("Total documentos en MongoDB", f"{total_mongo:,}")

        res_pais = list(db["accidentes"].aggregate([
            {"$group": {"_id": "$pais", "total": {"$sum": 1}}},
            {"$sort": {"total": -1}}
        ]))
        df_pais = pd.DataFrame([{"pais": r["_id"], "total": r["total"]} for r in res_pais])
        df_pais["pct"] = (df_pais["total"] / df_pais["total"].sum() * 100).round(2)
        st.subheader("% documentos por país")
        st.bar_chart(df_pais.set_index("pais")["pct"])
        st.dataframe(df_pais.rename(columns={"pais":"País","total":"Documentos","pct":"%"}),
                     use_container_width=True, hide_index=True)
        st.divider()

        st.markdown("> ❓ Distribución de gravedad en MongoDB")
        res_grav = list(db["accidentes"].aggregate([
            {"$match": {"gravedad": {"$ne": None}}},
            {"$group": {"_id": {"pais": "$pais", "gravedad": "$gravedad"}, "total": {"$sum": 1}}},
            {"$sort": {"total": -1}}
        ]))
        if res_grav:
            df_g = pd.DataFrame([{
                "pais": r["_id"]["pais"], "gravedad": r["_id"]["gravedad"], "total": r["total"]
            } for r in res_grav])
            pais_m = st.selectbox("País", df_g["pais"].dropna().unique())
            df_gf = df_g[df_g["pais"] == pais_m].copy()
            df_gf["pct"] = (df_gf["total"] / df_gf["total"].sum() * 100).round(2)
            st.bar_chart(df_gf.set_index("gravedad")["pct"])

        st.divider()
        st.markdown("> ❓ Tipos de accidente por país")
        res_tipo = list(db["accidentes"].aggregate([
            {"$match": {"tipo_accidente": {"$nin": [None, "Sin datos"]}}},
            {"$group": {"_id": {"pais": "$pais", "tipo": "$tipo_accidente"}, "total": {"$sum": 1}}},
            {"$sort": {"total": -1}}, {"$limit": 100}
        ]))
        if res_tipo:
            df_tipo = pd.DataFrame([{
                "pais": r["_id"]["pais"], "tipo_accidente": r["_id"]["tipo"], "total": r["total"]
            } for r in res_tipo])
            pais_t = st.selectbox("País", df_tipo["pais"].dropna().unique(), key="pais_tipo")
            df_tf = df_tipo[df_tipo["pais"] == pais_t].head(10).copy()
            df_tf["pct"] = (df_tf["total"] / df_tf["total"].sum() * 100).round(2)
            st.bar_chart(df_tf.set_index("tipo_accidente")["pct"])

        client.close()

    except Exception as e:
        st.error("No se pudo conectar a MongoDB.")
        st.exception(e)

    st.caption("Consultas MongoDB — framework de agregación nativo (MongoDB, Inc., 2024).")