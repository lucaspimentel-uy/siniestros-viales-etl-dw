"""
app.py — Dashboard de Siniestros Viales
Proyecto LIDIA · Grupo 04 · UTEC ITR Norte
Uruguay · Brasil · España (2018–2025)
Modelo nuevo: gravedad {fatal | grave | leve | solo_danos} en tabla accidentes.
"""

import sys
from pathlib import Path
from urllib.parse import quote_plus

import pandas as pd
import streamlit as st
from sqlalchemy import create_engine, text

# Bootstrap: la raíz del repo (para `config`) y dashboard/ (para `constants`) en
# sys.path. Este archivo está en dashboard/ → un nivel bajo la raíz. Sin rutas
# absolutas. Insertar dashboard/ explícitamente hace robusto `import constants`
# tanto en `streamlit run` como en el harness AppTest.
_HERE = Path(__file__).resolve().parent          # dashboard/
_ROOT = str(_HERE.parent)                          # raíz del repo
for _p in (str(_HERE), _ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from config import (
    PG_HOST, PG_PORT, PG_DB, PG_USER, PG_PASSWORD,
    MONGO_DB, get_mongo_client,
)
from constants import (  # fuente única de verdad visual (ver dashboard/constants.py)
    GRAVEDADES, POBLACION, PAISES, PLOTLY_TEMPLATE,
    COLOR_SEVERIDAD, COLOR_PAIS, ETIQUETA_SEVERIDAD,
    NOTA_BRASIL, NOTA_ESPANA, NOTA_GEO, NOTA_RENAEST_2018, NOTA_COVID, FUENTE,
    etiqueta_sev, color_sev, colores_sev, etiquetas_sev,
    color_sev_rgb, fmt_int, fmt_num, fmt_pct,
)

# ── Constantes derivadas de la paleta central (color-blind safe, WCAG AA) ────
COLORES = colores_sev(GRAVEDADES)  # [fatal, grave, leve, solo_danos]

st.set_page_config(page_title="Siniestros Viales — Grupo 04", page_icon="🚗", layout="wide")

# ── Conexión PostgreSQL ──────────────────────────────────────────────────
# Engine SQLAlchemy (con pool): elimina el UserWarning de pandas por usar una
# conexión psycopg2 cruda y mantiene max_parallel_workers_per_gather=0 por la
# restricción de /dev/shm del entorno Docker (ver §4.2.6).
@st.cache_resource
def get_engine():
    url = (f"postgresql+psycopg2://{PG_USER}:{quote_plus(PG_PASSWORD or '')}"
           f"@{PG_HOST}:{PG_PORT}/{PG_DB}")
    return create_engine(
        url, pool_pre_ping=True,
        connect_args={"options": "-c max_parallel_workers_per_gather=0"},
    )

# ── Conexión MongoDB (cliente reutilizable + agregaciones cacheadas) ───────
@st.cache_resource
def get_mongo():
    return get_mongo_client(serverSelectionTimeoutMS=8000)

@st.cache_data(ttl=3600, show_spinner="Agregando en MongoDB…")
def mongo_agg(coll, pipeline):
    return list(get_mongo()[MONGO_DB][coll].aggregate(pipeline))

# ── Helpers ────────────────────────────────────────────────────────────────
# Caché de 1 h sobre cada consulta: las Q tardan 15–42 s sin caché (§4.2.6), así
# que la primera carga las ejecuta y las siguientes son instantáneas. show_spinner
# da feedback de "cargando" en cada cache-miss sin tener que envolver cada llamada.
@st.cache_data(ttl=3600, show_spinner="Consultando base de datos…")
def query(sql, params=None):
    with get_engine().connect() as conn:
        return pd.read_sql(text(sql), conn, params=params or {})

def tasa(df, col, nuevo):
    if "pais" in df.columns:
        df[nuevo] = df.apply(
            lambda r: round(r[col] / POBLACION.get(r["pais"], 1) * 100000, 2), axis=1)
    return df

def header(titulo, subtitulo=None):
    """Encabezado uniforme: título + subtítulo (la pregunta Qx) + divisoria sutil."""
    st.title(titulo)
    if subtitulo:
        st.markdown(f"##### {subtitulo}")
    st.divider()

def estilo(fig, **kw):
    """Aplica la plantilla limpia (plotly_white) y márgenes parejos a una figura Plotly."""
    fig.update_layout(template=PLOTLY_TEMPLATE, margin=dict(l=10, r=10, t=50, b=10))
    if kw:
        fig.update_layout(**kw)
    return fig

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
        "🚗 Tipos de Siniestro",
        "🗺️ Distribución Geográfica",
        "🌤️ Análisis Climático",
        "🦠 Impacto COVID-19",
        "🍷 Indicador WHO — Alcohol",
        "🗄️ Consulta MongoDB",
        "✅ Calidad & Cobertura",
    ])
    st.divider()
    # Feedback del filtro de país persistente: las páginas de detalle comparten el
    # widget key "pais_sel", por lo que la selección se mantiene al cambiar de página.
    if st.session_state.get("pais_sel"):
        st.caption(f"🌎 País (detalle): **{st.session_state['pais_sel']}** · persiste entre páginas")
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
            SELECT pais, SUM(total) AS total, SUM(fatal) AS fatales,
                   SUM(grave + leve) AS con_victimas, SUM(solo_danos) AS sin_victimas
            FROM proyecto.mv_acc_anio_pais
            GROUP BY pais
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
        # 3 columnas → 3 colores (fatal / grave+leve / solo_danos). Antes se pasaban
        # los 4 colores de COLORES y Streamlit lanzaba StreamlitAPIException.
        st.bar_chart(
            df.set_index("pais")[["pct_fatal", "pct_con_victimas", "pct_sin_victimas"]],
            color=[COLOR_SEVERIDAD["fatal"], COLOR_SEVERIDAD["grave"], COLOR_SEVERIDAD["solo_danos"]]
        )

        st.divider()
        st.subheader("Distribución global por gravedad (%)")
        df_grav = query("""
            SELECT gravedad, total FROM (
                SELECT 'fatal'      AS gravedad, SUM(fatal)      AS total FROM proyecto.mv_acc_anio_pais
                UNION ALL SELECT 'grave',      SUM(grave)      FROM proyecto.mv_acc_anio_pais
                UNION ALL SELECT 'leve',       SUM(leve)       FROM proyecto.mv_acc_anio_pais
                UNION ALL SELECT 'solo_danos', SUM(solo_danos) FROM proyecto.mv_acc_anio_pais
            ) g WHERE total > 0 ORDER BY total DESC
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

        st.caption("**Fuente:** UNASEV (UY) · RENAEST (BR) · DGT (ES), 2018–2025. "
                   "**Limitación:** Brasil concentra ~89 % del volumen, por eso la comparación es "
                   "siempre por **tasas/100k hab. y proporciones intra-país**, nunca por volúmenes "
                   "absolutos agregados.")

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
            SELECT anio, pais, total
            FROM proyecto.mv_acc_anio_pais
            WHERE anio BETWEEN 2018 AND 2025
            ORDER BY anio, pais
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
                SELECT anio, SUM(total) AS total
                FROM proyecto.mv_acc_anio_pais
                WHERE anio BETWEEN 2018 AND 2025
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
            SELECT mes, pais, total
            FROM proyecto.mv_acc_mes_pais
            ORDER BY mes, pais
        """)
        totales_p = df_mes.groupby("pais")["total"].sum().to_dict()
        df_mes["pct"] = df_mes.apply(
            lambda r: round(r["total"] / totales_p[r["pais"]] * 100, 2), axis=1)
        st.line_chart(df_mes.pivot(index="mes", columns="pais", values="pct").fillna(0))
        st.caption("Eje Y: % del total anual de siniestros por país")
        st.info("El **índice de disrupción COVID-19** (baseline 2018–2019) se analiza "
                "en detalle en la página **🦠 Impacto COVID-19**.")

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
            SELECT pais, SUM(total) AS total, SUM(fatal) AS fatales,
                   ROUND(SUM(fatal)*100.0/NULLIF(SUM(total),0),3) AS pct_fatal
            FROM proyecto.mv_acc_anio_pais
            GROUP BY pais ORDER BY pct_fatal DESC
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
            SELECT anio, pais,
                   ROUND(fatal*100.0/NULLIF(total,0),3) AS pct_fatal
            FROM proyecto.mv_acc_anio_pais
            WHERE anio BETWEEN 2018 AND 2025
            ORDER BY anio, pais
        """)
        st.line_chart(df_anual.pivot(index="anio", columns="pais", values="pct_fatal").fillna(0))
        st.caption("Eje Y: % fatales / total por año y país")
        st.divider()

        st.markdown("> ❓ **Q4:** ¿En qué día de la semana ocurre el mayor % de siniestros?")
        df_dia = query("""
            SELECT dia, num_dia, pais, total
            FROM proyecto.mv_acc_dia_pais
            ORDER BY num_dia, pais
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
            WITH p AS (
                SELECT pais, SUM(fatal) AS fatal, SUM(grave) AS grave,
                       SUM(leve) AS leve, SUM(solo_danos) AS solo_danos
                FROM proyecto.mv_acc_anio_pais GROUP BY pais
            )
            SELECT pais, gravedad, total FROM (
                SELECT pais, 'fatal'      AS gravedad, fatal      AS total FROM p
                UNION ALL SELECT pais, 'grave',      grave      FROM p
                UNION ALL SELECT pais, 'leve',       leve       FROM p
                UNION ALL SELECT pais, 'solo_danos', solo_danos FROM p
            ) x WHERE total > 0 ORDER BY pais, total DESC
        """)
        totales = df_res.groupby("pais")["total"].sum().to_dict()
        df_res["pct"] = df_res.apply(
            lambda r: round(r["total"] / totales[r["pais"]] * 100, 2), axis=1)
        df_piv = df_res.pivot_table(index="pais", columns="gravedad", values="pct", aggfunc="sum").fillna(0)
        cols_ord = [c for c in GRAVEDADES if c in df_piv.columns]
        st.bar_chart(df_piv[cols_ord], color=COLORES[:len(cols_ord)])
        st.caption("Eje Y: % sobre el total de siniestros por país")
        st.dataframe(df_piv[cols_ord].round(2), use_container_width=True)
        st.warning("**Limitación BR:** RENAEST no distingue heridos graves de leves → la categoría "
                   "`grave` es siempre NULL para Brasil; su `leve` sobreestima `{grave ∪ leve}` (§4.3.2).")
        st.divider()

        st.markdown("> ❓ **Q3:** % de siniestros fatales por franja horaria")
        df_hora = query("""
            SELECT pais, hora, total,
                   ROUND(fatal*100.0/NULLIF(total,0),2) AS pct_fatal
            FROM proyecto.mv_acc_hora_pais
            ORDER BY pais, hora
        """)
        pais_sel = st.selectbox("País", ["Uruguay","Brasil","España"], key="pais_sel")
        df_h = df_hora[df_hora["pais"] == pais_sel].copy()
        df_h["pct_total"] = (df_h["total"] / df_h["total"].sum() * 100).round(2)
        c1, c2 = st.columns(2)
        with c1:
            st.subheader(f"% siniestros por hora — {pais_sel}")
            st.bar_chart(df_h.set_index("hora")["pct_total"])
        with c2:
            st.subheader(f"% fatales por hora — {pais_sel}")
            st.bar_chart(df_h.set_index("hora")["pct_fatal"], color=[COLOR_SEVERIDAD["fatal"]])
        st.divider()

        st.markdown("> ❓ **Q4:** % de siniestros y fatales por día de semana")
        df_dia = query("""
            SELECT pais, dia, num_dia, total,
                   ROUND(fatal*100.0/NULLIF(total,0),2) AS pct_fatal
            FROM proyecto.mv_acc_dia_pais
            ORDER BY pais, num_dia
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
            # Gráfico descompuesto por país (3 columnas): no se fuerza un único
            # color (antes color=["#C00000"] rompía con 3 columnas → 1 color).
            st.bar_chart(df_dia.pivot_table(
                index="dia", columns="pais", values="pct_fatal", aggfunc="mean").fillna(0))

    except Exception as e:
        st.error("Error cargando datos.")
        st.exception(e)

# ══════════════════════════════════════════════════════════════════════════
# PÁGINA — TIPOS DE SINIESTRO  (Q7)
# ══════════════════════════════════════════════════════════════════════════
elif pagina == "🚗 Tipos de Siniestro":
    import plotly.graph_objects as go

    st.title("🚗 Tipos de Siniestro Predominantes")
    st.markdown("> ❓ **Q7:** ¿Qué tipos de siniestro predominan en cada país?")
    st.caption("Distribución porcentual sobre el total de siniestros con tipo informado, por país.")
    st.divider()

    # Catálogo DGT (España): el ETL conserva el código numérico original (sin homologar).
    DGT_TIPOS = {
        1: "Colisión frontal", 2: "Colisión fronto-lateral", 3: "Colisión lateral",
        4: "Alcance trasero", 5: "Colisión múltiple", 6: "Atropello de persona",
        7: "Salida de vía", 9: "Vuelco", 10: "Choque c/ obstáculo en calzada",
        12: "Caída moto/bici", 15: "Otro", 16: "Choque con animal",
        18: "Incendio", 19: "Atropello de peatón", 20: "Sin determinar",
    }

    def etiqueta_tipo(pais, tipo):
        if pais == "España":
            try:
                cod = int(float(tipo))
                return f"{cod} — {DGT_TIPOS.get(cod, 'Código DGT ' + str(cod))}"
            except (ValueError, TypeError):
                return str(tipo)
        return str(tipo).strip()

    try:
        with st.spinner("Agregando tipos de siniestro…"):
            df_tipo = query("""
                SELECT pais, tipo_accidente, total,
                       ROUND(fatal*100.0/NULLIF(total,0),2) AS pct_fatal
                FROM proyecto.mv_acc_tipo_pais
            """)

        c1, c2 = st.columns([1, 3])
        with c1:
            pais_t = st.selectbox("País", ["Uruguay", "Brasil", "España"], key="pais_sel")
            top_n  = st.slider("Top N", 5, 15, 10, key="topn_tipo_q7")

        d = df_tipo[df_tipo["pais"] == pais_t].copy()
        if d.empty:
            st.info("Sin datos de tipo para el país seleccionado.")
        else:
            tot = d["total"].sum()
            d["pct"] = (d["total"] / tot * 100).round(2)
            d["etiqueta"] = d["tipo_accidente"].apply(lambda t: etiqueta_tipo(pais_t, t))
            d = d.sort_values("total", ascending=False).head(top_n)

            with c1:
                st.metric("Tipos distintos", f"{df_tipo[df_tipo['pais']==pais_t].shape[0]}")
                st.metric("Más frecuente", d.iloc[0]["etiqueta"][:26], f"{d.iloc[0]['pct']}%")

            with c2:
                dd = d.sort_values("total")  # asc → la barra mayor queda arriba
                fig = go.Figure(go.Bar(
                    x=dd["pct"], y=dd["etiqueta"], orientation="h",
                    marker_color="#2E75B6",
                    customdata=dd[["total", "pct_fatal"]].values,
                    hovertemplate="%{y}<br>%{x:.2f}% del total<br>"
                                  "n=%{customdata[0]:,}<br>%{customdata[1]:.2f}% fatal<extra></extra>",
                ))
                fig.update_layout(
                    title=f"Top {top_n} tipos — {pais_t}",
                    xaxis_title="% del total de siniestros con tipo", yaxis_title="",
                    height=440, margin=dict(l=10, r=10, t=40, b=10),
                )
                st.plotly_chart(fig, use_container_width=True)

            st.dataframe(
                d[["etiqueta", "total", "pct", "pct_fatal"]].rename(columns={
                    "etiqueta": "Tipo", "total": "Total", "pct": "% del total", "pct_fatal": "% fatal"
                }), use_container_width=True, hide_index=True)

        # Fuente + limitaciones (rúbrica D5)
        st.caption("**Fuente:** UNASEV (UY) · RENAEST (BR) · DGT (ES) — total de siniestros con tipo informado.")
        if pais_t == "Brasil":
            st.warning("**Limitación BR:** 'DESCONHECIDO' + 'NAO INFORMADO' suman ≈31 % de los "
                       "registros sin clasificar — la mayor limitación de calidad en la tipología.")
        elif pais_t == "España":
            st.warning("**Limitación ES:** `tipo_accidente` conserva el **código numérico DGT** "
                       "original (decodificado arriba); no se homologó con UY/BR en el ETL.")
        else:
            st.warning("**Nota UY:** algunos rótulos pueden mostrar artefactos de encoding Latin-1. "
                       "'Caída' refiere principalmente a motociclistas (nomenclatura UNASEV).")
        st.info("**Limitación de comparabilidad:** los vocabularios de tipo de las tres fuentes no "
                "están homologados entre sí; la comparación directa entre países requiere una tabla "
                "de mapeo, fuera del alcance de esta entrega (§4.3.7).")

    except Exception as e:
        st.error("Error cargando tipos de siniestro.")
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
            pais_geo = st.selectbox("País", ["Uruguay", "Brasil", "España"], key="pais_sel")
        with col2:
            anio_geo = st.selectbox("Año", list(range(2025, 2017, -1)))

        df_region = query("""
            SELECT region, total, fatal AS fatales,
                   ROUND(total*100.0 / SUM(total) OVER(), 2) AS pct_total,
                   ROUND(fatal*100.0 / NULLIF(total,0), 2)   AS pct_fatal
            FROM proyecto.mv_acc_region_pais
            WHERE pais = :pais
            ORDER BY total DESC LIMIT 20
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

        COLOR_MAP = {g: color_sev_rgb(g, 200) for g in GRAVEDADES}
        df_mapa = query("""
            SELECT a.latitud, a.longitud, a.gravedad
            FROM proyecto.accidentes a
            JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
            WHERE u.pais = :pais
              AND EXTRACT(YEAR FROM a.fecha) = :anio
              AND a.latitud IS NOT NULL AND a.longitud IS NOT NULL
              AND a.latitud BETWEEN -60 AND 60
              AND a.longitud BETWEEN -90 AND 20
            LIMIT 50000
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
        st.caption("**Fuente:** UNASEV · RENAEST · DGT. **Limitación:** cobertura geoespacial = "
                   "33,0 % de los registros con coordenadas válidas (UY 100 % · BR 33,8 % · ES 0 %); "
                   "España no tiene coordenadas directas (centroides de provincia). El mapa muestra "
                   "una muestra de hasta 50.000 puntos por país-año.")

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
            SELECT pais, SUM(total) AS total, SUM(con_clima) AS con_clima,
                   ROUND(SUM(con_clima)*100.0/NULLIF(SUM(total),0),1) AS pct
            FROM proyecto.mv_acc_anio_pais
            GROUP BY pais ORDER BY pais
        """)
        st.subheader("Cobertura de datos climáticos")
        st.dataframe(df_cob.rename(columns={
            "pais":"País","total":"Total","con_clima":"Con clima","pct":"Cobertura %"
        }), use_container_width=True, hide_index=True)
        st.divider()

        st.markdown("> ❓ **Q8:** ¿La lluvia incrementa el % de fatales?")
        df_lluvia = query("""
            SELECT pais, condicion, total,
                   ROUND(fatal*100.0/NULLIF(total,0),2) AS pct_fatal
            FROM proyecto.mv_acc_clima_lluvia
            ORDER BY pais, condicion
        """)
        st.subheader("% Fatal: Con lluvia vs Sin lluvia")
        st.bar_chart(df_lluvia.pivot_table(
            index="pais", columns="condicion", values="pct_fatal").fillna(0))
        st.divider()

        pais_clima = st.selectbox("País", ["Uruguay","Brasil","España"], key="pais_sel")
        df_est = query("""
            SELECT estado_climatico, total,
                   ROUND(total*100.0/SUM(total) OVER(),2) AS pct_siniestros,
                   ROUND(fatal*100.0/NULLIF(total,0),2)   AS pct_fatal
            FROM proyecto.mv_acc_clima_estado
            WHERE pais = :pais
            ORDER BY total DESC LIMIT 10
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
            SELECT pais, SUM(total) AS total, SUM(fatal) AS fatales
            FROM proyecto.mv_acc_anio_pais
            GROUP BY pais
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
            SELECT anio, pais, total
            FROM proyecto.mv_acc_anio_pais
            WHERE anio BETWEEN 2018 AND 2024
            ORDER BY anio, pais
        """)
        df_anual["tasa_100k"] = df_anual.apply(
            lambda r: round(r["total"] / POBLACION.get(r["pais"], 1) * 100000, 2), axis=1)
        df_pivot = df_anual.pivot(index="anio", columns="pais", values="tasa_100k").fillna(0)

        COLORES_PAIS = COLOR_PAIS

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
        br_solo_2019 = st.toggle(
            "Brasil: usar baseline **solo-2019** (corrige la cobertura parcial de RENAEST 2018)",
            value=False, key="br_baseline_2019")
        if br_solo_2019:
            st.info("**Artefacto Brasil (§4.3.1):** los ficheros RENAEST de 2018 tienen cobertura "
                    "parcial en los primeros meses (749.134 vs 1.031.973 en 2019), por lo que un "
                    "baseline promedio 2018–2019 queda artificialmente bajo e **infla** el índice de "
                    "disrupción de Brasil (lo vuelve muy positivo). Con baseline **solo-2019** el "
                    "salto de Brasil se atenúa. Uruguay y España conservan el promedio 2018–2019, "
                    "cuyas fuentes no presentan este sesgo de cobertura.")
        df_dis = query("""
            WITH base AS (
                SELECT pais,
                       CASE
                         WHEN pais = 'Brasil' AND :br_solo_2019 THEN
                              SUM(total) FILTER (WHERE anio = 2019)::numeric
                         ELSE SUM(total)::numeric / 2
                       END AS promedio_base
                FROM proyecto.mv_acc_anio_pais
                WHERE anio IN (2018, 2019)
                GROUP BY pais
            ),
            anual AS (
                SELECT pais, anio, total::numeric AS total
                FROM proyecto.mv_acc_anio_pais
                WHERE anio BETWEEN 2020 AND 2024
            )
            SELECT a.pais, a.anio,
                   ROUND((a.total / b.promedio_base - 1) * 100, 2) AS indice_pct
            FROM anual a JOIN base b ON a.pais = b.pais
            ORDER BY a.pais, a.anio
        """, params={"br_solo_2019": br_solo_2019})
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
            WITH per AS (
                SELECT pais,
                       CASE WHEN anio BETWEEN 2018 AND 2019 THEN 'Pre-COVID'
                            WHEN anio BETWEEN 2020 AND 2022 THEN 'Durante COVID'
                            WHEN anio BETWEEN 2023 AND 2024 THEN 'Post-COVID' END AS periodo,
                       SUM(fatal) AS fatal, SUM(grave) AS grave,
                       SUM(leve)  AS leve,  SUM(solo_danos) AS solo_danos
                FROM proyecto.mv_acc_anio_pais
                WHERE anio BETWEEN 2018 AND 2024
                GROUP BY pais, periodo
            )
            SELECT pais, periodo, gravedad, total FROM (
                SELECT pais, periodo, 'fatal'      AS gravedad, fatal      AS total FROM per
                UNION ALL SELECT pais, periodo, 'grave',      grave      FROM per
                UNION ALL SELECT pais, periodo, 'leve',       leve       FROM per
                UNION ALL SELECT pais, periodo, 'solo_danos', solo_danos FROM per
            ) x WHERE total > 0
        """)
        totales_pp = df_grav.groupby(["pais", "periodo"])["total"].sum().reset_index()
        totales_pp.columns = ["pais", "periodo", "tot_periodo"]
        df_grav = df_grav.merge(totales_pp, on=["pais", "periodo"])
        df_grav["pct"] = (df_grav["total"] / df_grav["tot_periodo"] * 100).round(2)

        PERIODO_ORDER = ["Pre-COVID", "Durante COVID", "Post-COVID"]
        COLOR_GRAV = COLOR_SEVERIDAD

        pais_q10 = st.selectbox("País", ["Uruguay", "Brasil", "España"], key="pais_sel")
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
# PÁGINA — INDICADOR MACRO WHO · ALCOHOL PER CÁPITA
# ══════════════════════════════════════════════════════════════════════════
elif pagina == "🍷 Indicador WHO — Alcohol":
    import plotly.graph_objects as go

    st.title("🍷 Indicador macro — Consumo de alcohol per cápita (WHO)")
    st.markdown("> Cruce del indicador **WHO/GHO SA_0000001688** (litros de alcohol puro per "
                "cápita/año, población ≥15) con la **tasa de fatalidad** vial por país-año.")
    st.caption("JOIN semántico por país + año (sin FK directa). Cobertura WHO: 2018–2022.")
    st.divider()

    COLORES_PAIS = COLOR_PAIS

    try:
        with st.spinner("Cruzando siniestralidad con el indicador WHO…"):
            df_who = query("""
                SELECT m.pais, m.anio, m.total,
                       m.fatal AS fatales,
                       ROUND(100.0 * m.fatal / NULLIF(m.total, 0), 2) AS pct_fatal,
                       iw.valor AS alcohol
                FROM proyecto.mv_acc_anio_pais m
                LEFT JOIN proyecto.indicador_who iw
                    ON  iw.pais          = m.pais
                    AND iw.anio          = m.anio
                    AND iw.indicador_cod = 'SA_0000001688'
                    AND iw.sexo          = 'TOTAL'
                WHERE m.pais IN ('Uruguay', 'Brasil', 'España')
                  AND m.anio BETWEEN 2018 AND 2022
                ORDER BY m.pais, m.anio
            """)
        df_who = df_who.dropna(subset=["alcohol"]).copy()
        df_who["alcohol"] = df_who["alcohol"].astype(float)

        # ── KPIs: consumo medio 2018–2022 por país ─────────────────────────
        st.subheader("Consumo medio de alcohol per cápita 2018–2022")
        kpis = df_who.groupby("pais")["alcohol"].mean().round(2)
        cols = st.columns(len(kpis))
        for col_, (p, v) in zip(cols, kpis.items()):
            col_.metric(p, f"{v:.2f} L", help="Litros de alcohol puro per cápita/año (media 2018–2022)")
        st.divider()

        c1, c2 = st.columns(2)

        # ── Serie temporal: alcohol per cápita por país ────────────────────
        with c1:
            st.subheader("Alcohol per cápita por país (2018–2022)")
            fig_ts = go.Figure()
            for p in ["Brasil", "España", "Uruguay"]:
                d = df_who[df_who["pais"] == p]
                fig_ts.add_trace(go.Scatter(
                    x=d["anio"], y=d["alcohol"], mode="lines+markers", name=p,
                    line=dict(color=COLORES_PAIS[p], width=2.5), marker=dict(size=8)))
            fig_ts.update_layout(
                xaxis_title="Año", yaxis_title="Litros per cápita/año",
                legend_title="País", height=380,
                xaxis=dict(tickmode="linear", dtick=1))
            st.plotly_chart(fig_ts, use_container_width=True)

        # ── Scatter: alcohol (X) vs % fatal (Y), punto por país-año ────────
        with c2:
            st.subheader("Alcohol per cápita vs. % de siniestros fatales")
            fig_sc = go.Figure()
            for p in ["Brasil", "España", "Uruguay"]:
                d = df_who[df_who["pais"] == p]
                fig_sc.add_trace(go.Scatter(
                    x=d["alcohol"], y=d["pct_fatal"], mode="markers+text",
                    name=p, text=d["anio"].astype(str), textposition="top center",
                    textfont=dict(size=9),
                    marker=dict(size=13, color=COLORES_PAIS[p], line=dict(width=1, color="white")),
                    hovertemplate=(p + "<br>Año %{text}<br>Alcohol %{x:.2f} L"
                                   "<br>%{y:.2f}% fatal<extra></extra>")))
            fig_sc.update_layout(
                xaxis_title="Alcohol per cápita (L/año)", yaxis_title="% siniestros fatales",
                legend_title="País", height=380)
            st.plotly_chart(fig_sc, use_container_width=True)

        # ── Tabla de los 15 pares país-año ─────────────────────────────────
        st.dataframe(
            df_who[["pais", "anio", "total", "fatales", "pct_fatal", "alcohol"]].rename(columns={
                "pais": "País", "anio": "Año", "total": "Siniestros", "fatales": "Fatales",
                "pct_fatal": "% fatal", "alcohol": "Alcohol L/cápita"}),
            use_container_width=True, hide_index=True)

        # ── Caveat obligatorio (rúbrica) ───────────────────────────────────
        st.caption("**Fuente:** WHO Global Health Observatory — indicador SA_0000001688 "
                   "(alcohol total per cápita, ≥15 años). Cobertura 2018–2022 (sin 2023–2024).")
        st.warning("**Correlación ecológica país-año, no inferencia causal individual.** "
                   "Subconjunto reducido (15 pares país-año, 2018–2022).")

    except Exception as e:
        st.error("Error cargando el indicador WHO.")
        st.exception(e)

# ══════════════════════════════════════════════════════════════════════════
# PÁGINA 8 — CONSULTA MONGODB
# ══════════════════════════════════════════════════════════════════════════
elif pagina == "🗄️ Consulta MongoDB":
    import pydeck as pdk

    st.title("🗄️ Consulta NoSQL — MongoDB")
    st.markdown("> ❓ **Q9:** Distribución geoespacial de siniestros en áreas metropolitanas "
                "(índice **2dsphere** sobre `ubicacion.coordenadas`).")
    st.caption("Capa documental: espejo de los 9.266.912 registros con coordenadas GeoJSON Point "
               "en orden obligatorio [longitud, latitud].")
    st.divider()

    try:
        db  = get_mongo()[MONGO_DB]
        col = db["accidentes"]

        # ── Usabilidad REAL del índice 2dsphere ────────────────────────────
        # En este entorno el índice figura en getIndexes() pero el planner no lo
        # usa (ver changelog §Q9). Se prueba con un $near acotado en lugar de
        # confiar en el catálogo: así no se muestra "Activo" falsamente ni se
        # lanza un count completo (collscan de 9,26 M) sobre un índice inservible.
        try:
            list(col.find({"ubicacion.coordenadas": {"$near": {
                "$geometry": {"type": "Point", "coordinates": [-56.1882, -34.9011]},
                "$maxDistance": 100}}}).limit(1))
            geo_usable = True
        except Exception:
            geo_usable = False

        # ── Cobertura por país en una sola agregación (evita 6 collscans) ──
        cov_res = mongo_agg("accidentes", [
            {"$group": {"_id": "$pais", "tot": {"$sum": 1},
                        "cg": {"$sum": {"$cond": [
                            {"$eq": [{"$type": "$ubicacion.coordenadas"}, "object"]}, 1, 0]}}}}
        ])
        cov_df = pd.DataFrame([{"País": r["_id"], "Documentos": r["tot"],
                               "Con coords": r["cg"]} for r in cov_res])
        total_mongo = int(cov_df["Documentos"].sum())
        con_coords  = int(cov_df["Con coords"].sum())

        k1, k2, k3 = st.columns(3)
        k1.metric("Documentos (NoSQL)", f"{total_mongo:,}")
        k2.metric("Con coordenadas GeoJSON", f"{con_coords:,}",
                  f"{con_coords/total_mongo*100:.1f}% del total")
        k3.metric("Índice 2dsphere", "Operativo ✅" if geo_usable else "No utilizable ⚠️")
        if not geo_usable:
            st.warning("El índice **2dsphere** existe en el catálogo pero el planificador no lo "
                       "utiliza en este entorno: `$geoWithin` opera por *collection scan* (resultados "
                       "correctos, sólo más lento) y `$geoNear`/`$near` no está disponible. "
                       "Detalle en el changelog del dashboard (§Q9).")
        st.divider()

        # ── Q9 · consulta geoespacial $geoWithin sobre área metropolitana ──
        st.subheader("📍 Siniestros en un radio · `$geoWithin` / `$centerSphere`")
        METROS = {
            "Montevideo (UY)": (-34.9011, -56.1882),
            "São Paulo (BR)":  (-23.5505, -46.6333),
            "Madrid (ES)":     ( 40.4168,  -3.7038),
        }
        cc1, cc2 = st.columns(2)
        with cc1:
            metro = st.selectbox("Área metropolitana", list(METROS.keys()))
        with cc2:
            radio_km = st.slider("Radio (km)", 1, 25, 5)
        lat0, lon0 = METROS[metro]
        center = [lon0, lat0]   # GeoJSON [lng, lat]
        geo_filter = {"ubicacion.coordenadas":
                      {"$geoWithin": {"$centerSphere": [center, radio_km / 6378.1]}}}

        st.code(
            'db.accidentes.find({\n'
            '  "ubicacion.coordenadas": {\n'
            f'    "$geoWithin": {{ "$centerSphere": [[{lon0}, {lat0}], {radio_km}/6378.1] }}\n'
            '  }\n})', language="javascript")

        with st.spinner(f"Buscando siniestros a ≤{radio_km} km de {metro}…"):
            campos = {"ubicacion.coordenadas": 1, "gravedad": 1, "_id": 0}
            docs = list(col.find(geo_filter, campos).limit(5000))
            # Conteo exacto sólo con índice (sin él, un count completo escanea 9,26 M).
            n_exacto = col.count_documents(geo_filter) if geo_usable else None

        if n_exacto is not None:
            st.success(f"**{n_exacto:,}** siniestros dentro de {radio_km} km de {metro} "
                       f"(hasta {len(docs):,} dibujados en el mapa).")
        else:
            st.info(f"Muestra de **{len(docs):,}** siniestros dentro del radio "
                    f"(conteo exacto omitido sin índice 2dsphere).")

        filas = []
        for d in docs:
            c = ((d.get("ubicacion") or {}).get("coordenadas") or {}).get("coordinates")
            if c and len(c) == 2:
                filas.append({"lon": c[0], "lat": c[1], "gravedad": d.get("gravedad") or "s/d"})
        if filas:
            dfm = pd.DataFrame(filas)
            COLOR_MAP = {g: color_sev_rgb(g, 200) for g in GRAVEDADES}
            dfm["color"] = dfm["gravedad"].apply(lambda g: COLOR_MAP.get(g, [46,117,182]))
            st.pydeck_chart(pdk.Deck(
                layers=[pdk.Layer("ScatterplotLayer", data=dfm,
                    get_position="[lon, lat]", get_color="color",
                    get_radius=80, pickable=True, opacity=0.7)],
                initial_view_state=pdk.ViewState(latitude=lat0, longitude=lon0, zoom=11, pitch=0),
                tooltip={"text": "Gravedad: {gravedad}"}, map_style="road"))
            st.caption("🔴 fatal · 🟠 grave · 🟡 leve · 🟢 solo_danos · 🔵 s/d")
        elif metro.startswith("Madrid"):
            st.info("**Madrid (ES):** España no tiene coordenadas a nivel de evento "
                    "(ubicación derivada de centroides de provincia) → 0 puntos geoespaciales.")
        else:
            st.info("Sin coordenadas en el radio: ampliá el radio o probá otra área.")

        # ── $geoNear (cercanía) — requiere índice 2dsphere utilizable ──────
        if geo_usable:
            st.divider()
            st.subheader("🎯 Siniestros más cercanos al centro · `$geoNear`")
            near_pipe = [
                # MongoDB 6 removió el parámetro 'limit' interno de $geoNear:
                # se usa una etapa $limit posterior.
                {"$geoNear": {"near": {"type": "Point", "coordinates": center},
                              "distanceField": "dist_m", "spherical": True,
                              "maxDistance": radio_km * 1000}},
                {"$limit": 10},
                {"$project": {"_id": 0, "fecha": 1, "gravedad": 1, "tipo_accidente": 1,
                              "dist_m": {"$round": ["$dist_m", 0]}}},
            ]
            try:
                with st.spinner("Ejecutando $geoNear…"):
                    cercanos = list(col.aggregate(near_pipe))
                if cercanos:
                    st.dataframe(pd.DataFrame(cercanos).rename(columns={
                        "fecha": "Fecha", "gravedad": "Gravedad",
                        "tipo_accidente": "Tipo", "dist_m": "Distancia (m)"}),
                        use_container_width=True, hide_index=True)
                    st.caption("`$geoNear` ordena por distancia y **requiere** el índice 2dsphere.")
                else:
                    st.info("Sin siniestros dentro del radio para `$geoNear`.")
            except Exception as ge:
                st.warning("`$geoNear` no disponible en esta colección "
                           f"({type(ge).__name__}). La consulta `$geoWithin` de arriba sí opera.")

        # ── Distribución de gravedad — agregación NoSQL nativa ─────────────
        st.divider()
        st.subheader("Distribución de gravedad por país · `$group`")
        res_grav = mongo_agg("accidentes", [
            {"$match": {"gravedad": {"$ne": None}}},
            {"$group": {"_id": {"pais": "$pais", "gravedad": "$gravedad"}, "total": {"$sum": 1}}},
        ])
        if res_grav:
            df_g = pd.DataFrame([{"pais": r["_id"]["pais"], "gravedad": r["_id"]["gravedad"],
                                  "total": r["total"]} for r in res_grav])
            pais_m = st.selectbox("País", PAISES, key="pais_sel")
            df_gf = df_g[df_g["pais"] == pais_m].copy()
            df_gf["pct"] = (df_gf["total"] / df_gf["total"].sum() * 100).round(2)
            orden = [g for g in GRAVEDADES if g in set(df_gf["gravedad"])]
            df_gf = df_gf.set_index("gravedad").reindex(orden).reset_index()
            import plotly.graph_objects as go_m
            fig_gm = go_m.Figure(go_m.Bar(
                x=[etiqueta_sev(g) for g in df_gf["gravedad"]], y=df_gf["pct"],
                marker_color=colores_sev(df_gf["gravedad"]),
                customdata=df_gf["total"],
                hovertemplate="%{x}<br>%{y:.2f}% · n=%{customdata:,}<extra></extra>"))
            estilo(fig_gm, xaxis_title="", yaxis_title="% de siniestros del país", height=340)
            st.plotly_chart(fig_gm, use_container_width=True)

        # ── Cobertura geoespacial por país ─────────────────────────────────
        st.divider()
        st.subheader("Cobertura geoespacial por país")
        cov_df["Cobertura %"] = (cov_df["Con coords"] / cov_df["Documentos"] * 100).round(1)
        st.dataframe(cov_df.sort_values("Documentos", ascending=False),
                     use_container_width=True, hide_index=True)
        st.caption("**Limitación geoespacial:** UY 100 % · BR 33,8 % · ES 0 %. España deriva la "
                   "ubicación de centroides de provincia (sin coordenada de evento); en Brasil "
                   "RENAEST tiene ≈55 % de coordenadas nulas. Cobertura global ≈ 33,0 % (§4.3.9).")

    except Exception as e:
        st.error("No se pudo consultar MongoDB.")
        st.exception(e)

    st.caption("Agregación y geoconsultas: framework nativo de MongoDB (MongoDB, Inc., 2024).")

# ══════════════════════════════════════════════════════════════════════════
# PÁGINA — CALIDAD & COBERTURA  (transparencia · rúbrica D5)
# ══════════════════════════════════════════════════════════════════════════
elif pagina == "✅ Calidad & Cobertura":
    st.title("✅ Calidad & Cobertura de Datos")
    st.markdown("> Transparencia de calidad por fuente: completitud de coordenadas, "
                "enriquecimiento climático y homologación de gravedad.")
    st.caption("Dimensiones DAMA (completitud/cobertura) por país sobre 9.266.912 registros.")
    st.divider()

    try:
        dfq = query("""
            SELECT pais,
                   SUM(total)        AS n,
                   SUM(con_coords)   AS con_coords,
                   SUM(con_clima)    AS con_clima,
                   SUM(con_gravedad) AS con_gravedad,
                   SUM(fatal) AS fatal, SUM(grave) AS grave,
                   SUM(leve)  AS leve,  SUM(solo_danos) AS solo_danos
            FROM proyecto.mv_acc_anio_pais
            GROUP BY pais ORDER BY n DESC
        """)
        n_tot  = int(dfq["n"].sum())
        cc_tot = int(dfq["con_coords"].sum())
        cl_tot = int(dfq["con_clima"].sum())
        cg_tot = int(dfq["con_gravedad"].sum())

        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Registros totales",     f"{n_tot:,}")
        k2.metric("Cobertura coordenadas", f"{cc_tot/n_tot*100:.1f}%", f"{cc_tot:,} regs")
        k3.metric("Cobertura clima",       f"{cl_tot/n_tot*100:.1f}%", f"{cl_tot:,} regs")
        k4.metric("Con gravedad",          f"{cg_tot/n_tot*100:.1f}%", f"{cg_tot:,} regs")
        st.divider()

        dfq["% coords"]   = (dfq["con_coords"]   / dfq["n"] * 100).round(1)
        dfq["% clima"]    = (dfq["con_clima"]    / dfq["n"] * 100).round(1)
        dfq["% gravedad"] = (dfq["con_gravedad"] / dfq["n"] * 100).round(1)

        st.subheader("Cobertura por país")
        c1, c2 = st.columns(2)
        with c1:
            st.bar_chart(dfq.set_index("pais")[["% coords", "% clima"]])
            st.caption("% de registros con coordenadas válidas y con enriquecimiento climático")
        with c2:
            st.dataframe(
                dfq[["pais", "n", "% coords", "% clima", "% gravedad"]].rename(columns={"pais": "País"}),
                use_container_width=True, hide_index=True)
        st.divider()

        st.subheader("Distribución de gravedad por país (%)")
        grav_pct = dfq.copy()
        for g in GRAVEDADES:
            grav_pct[g] = (grav_pct[g] / grav_pct["n"] * 100).round(2)
        st.bar_chart(grav_pct.set_index("pais")[GRAVEDADES], color=COLORES)
        st.dataframe(grav_pct.set_index("pais")[GRAVEDADES].round(2), use_container_width=True)
        st.caption("🔴 fatal · 🟠 grave · 🟡 leve · 🟢 solo_danos (% sobre el total de cada país)")

        st.warning("**Limitaciones de calidad documentadas:** "
                   "(a) **Brasil**: `grave`=NULL (RENAEST no lo registra) y ≈31 % de tipos sin "
                   "clasificar; ≈33,8 % con coordenadas. "
                   "(b) **España**: 0 % de coordenadas a nivel de evento (centroides de provincia) "
                   "y 0 % de `solo_danos` (DGT no reporta esa categoría). "
                   "(c) **Clima**: enriquecimiento parcial limitado a las combinaciones más "
                   "frecuentes (UY 7,0 % · BR 0,5 % · ES 0 %).")
        st.caption("**Fuente:** vistas materializadas sobre proyecto.accidentes (9.266.912 regs).")

    except Exception as e:
        st.error("Error cargando datos de calidad.")
        st.exception(e)