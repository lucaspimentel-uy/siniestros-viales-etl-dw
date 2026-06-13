"""
ui.py — Capa de shell visual del dashboard (sistema de diseño BI corporativo).
Proyecto LIDIA · UTEC ITR Norte 2026.

Centraliza el "marco" de la interfaz (NO los datos): CSS inyectado, hero header,
navbar superior y footer. Importa la paleta desde dashboard/constants.py para no
duplicar colores. Diseñado para funcionar tanto en streamlit 1.35.0 (imagen Docker)
como en 1.58 (host de dev): se ocultan los elementos de chrome por `data-testid`
estables y se evita cualquier API nueva de Streamlit.
"""
import streamlit as st
from streamlit_option_menu import option_menu

from constants import COLOR_SEVERIDAD  # paleta única (color-blind safe)

PRIMARY = "#0B5394"   # acento institucional (coherente con .streamlit/config.toml)

# ── Variables de color (única fuente: constants.COLOR_SEVERIDAD) ─────────────
_VARS = f""":root {{
  --primary:{PRIMARY}; --primary-d:#083a68;
  --bg:#F7F9FB; --card:#FFFFFF; --text:#1F2937; --muted:#5B6677;
  --border:#E5E9F0;
  --fatal:{COLOR_SEVERIDAD['fatal']}; --grave:{COLOR_SEVERIDAD['grave']};
  --leve:{COLOR_SEVERIDAD['leve']}; --solo:{COLOR_SEVERIDAD['solo_danos']};
}}"""

# ── Reglas (string plano: las llaves CSS son literales, sin f-string) ────────
_RULES = """
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

html, body, [data-testid="stAppViewContainer"], [class*="css"] {
  font-family: 'Inter', -apple-system, 'Segoe UI', sans-serif;
}

/* Fondo de la app (gris muy claro para que las tarjetas blancas resalten) */
[data-testid="stAppViewContainer"] { background: var(--bg); }

/* Ocultar el chrome de Streamlit (selectores estables en 1.35 y 1.58) */
[data-testid="stHeader"], [data-testid="stToolbar"], [data-testid="stDecoration"] { display: none !important; }
#MainMenu { visibility: hidden; }
footer { visibility: hidden; height: 0; }
section[data-testid="stSidebar"], [data-testid="collapsedControl"],
[data-testid="stSidebarCollapsedControl"] { display: none !important; }

/* Contenedor principal: ancho cómodo y menos padding superior */
.block-container, [data-testid="stMainBlockContainer"] {
  padding-top: 1.1rem; padding-bottom: 2.2rem; max-width: 1320px;
}

/* Hero header por sección */
.lidia-hero {
  background: linear-gradient(95deg, var(--primary), #1565C0);
  color: #fff; padding: 18px 24px; border-radius: 14px; margin: 0 0 16px 0;
  box-shadow: 0 3px 10px rgba(11,83,148,.18);
}
.lidia-hero-title { font-size: 1.55rem; font-weight: 700; letter-spacing: .2px; line-height: 1.2; }
.lidia-hero-sub   { font-size: .95rem; font-weight: 400; opacity: .92; margin-top: 5px; }

/* Tarjetas KPI: se estiliza el contenedor con borde que envuelve cada st.metric */
div[data-testid="stVerticalBlockBorderWrapper"]:has([data-testid="stMetric"]) {
  background: var(--card); border: 1px solid var(--border) !important;
  border-left: 4px solid var(--primary) !important; border-radius: 12px;
  padding: 4px 10px; box-shadow: 0 1px 4px rgba(16,24,40,.06);
}
[data-testid="stMetricValue"] { font-size: 1.7rem; font-weight: 700; color: var(--text); }
[data-testid="stMetricLabel"] p {
  font-size: .72rem; text-transform: uppercase; letter-spacing: .5px;
  color: var(--muted); font-weight: 600;
}

/* Charts y tablas como tarjetas */
[data-testid="stPlotlyChart"], [data-testid="stDataFrame"], [data-testid="stTable"] {
  background: var(--card); border: 1px solid #E9EDF2; border-radius: 12px;
  padding: 8px; box-shadow: 0 1px 3px rgba(16,24,40,.05);
}

/* Jerarquía tipográfica de subtítulos de sección */
.block-container h2 { color: var(--text); font-weight: 700; }
.block-container h3 {
  color: var(--primary); font-weight: 600;
  border-bottom: 1px solid #EEF1F5; padding-bottom: 4px; margin-top: .4rem;
}

/* Blockquotes (las preguntas «> ❓ Qx») */
.block-container blockquote {
  border-left: 3px solid var(--primary); background: #F4F8FC;
  padding: 8px 14px; border-radius: 8px; color: #33414F;
}

/* Footer informativo */
.lidia-footer {
  color: var(--muted); font-size: .8rem; text-align: center;
  padding: 10px 0 0 0; border-top: 1px solid var(--border); margin-top: 8px;
}
"""

CSS = _VARS + _RULES


def inject_css():
    """Inyecta el sistema de diseño una vez por render (idempotente)."""
    st.markdown(f"<style>{CSS}</style>", unsafe_allow_html=True)


def hero(titulo, subtitulo=None):
    """Encabezado de sección como banner (reemplaza el antiguo st.title + caption)."""
    sub = f'<div class="lidia-hero-sub">{subtitulo}</div>' if subtitulo else ""
    st.markdown(
        f'<div class="lidia-hero"><div class="lidia-hero-title">{titulo}</div>{sub}</div>',
        unsafe_allow_html=True,
    )


def render_navbar(items, icons=None, key="nav"):
    """Navbar horizontal superior (streamlit-option-menu). Devuelve la etiqueta elegida.

    Las 11 secciones se muestran con etiquetas cortas + icono; el contenedor permite
    `flex-wrap` para bajar a una segunda fila en pantallas angostas.
    """
    return option_menu(
        menu_title=None, options=list(items), icons=icons, default_index=0,
        orientation="horizontal", key=key,
        styles={
            "container": {
                "padding": "0.4rem 0.5rem", "background-color": "#FFFFFF",
                "border-radius": "12px", "box-shadow": "0 1px 4px rgba(16,24,40,.06)",
                "margin-bottom": "0.7rem", "flex-wrap": "wrap",
            },
            "icon": {"color": PRIMARY, "font-size": "0.95rem"},
            "nav-link": {
                "font-size": "0.82rem", "font-weight": "500", "color": "#1F2937",
                "padding": "0.35rem 0.7rem", "margin": "1px 2px", "border-radius": "8px",
                "--hover-color": "#EEF3F9",
            },
            "nav-link-selected": {
                "background-color": PRIMARY, "color": "#FFFFFF", "font-weight": "600",
            },
        },
    )


def footer():
    """Footer con marca, población de referencia y fuentes (lo que estaba en la sidebar)."""
    from constants import POBLACION, PAISES, fmt_int
    pob = " · ".join(f"{p} {fmt_int(POBLACION[p])}" for p in PAISES)
    st.markdown(
        '<div class="lidia-footer">'
        '🚗 <b>Grupo 04 · LIDIA · UTEC ITR Norte</b> — Uruguay · Brasil · España (2018–2025)'
        f'<br>Población de referencia: {pob}'
        ' &nbsp;·&nbsp; Fuentes: 🇺🇾 UNASEV · 🇧🇷 RENAEST · 🇪🇸 DGT'
        '</div>',
        unsafe_allow_html=True,
    )
