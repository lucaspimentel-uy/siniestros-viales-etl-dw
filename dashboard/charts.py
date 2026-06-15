"""
charts.py — Fábrica de figuras Plotly estilizadas (capa de presentación).
Proyecto LIDIA · UTEC ITR Norte 2026.

Unifica el "look" de TODAS las visualizaciones del dashboard. Antes convivían
gráficos Plotly ya estilizados con st.bar_chart / st.line_chart NATIVOS
(Vega-Lite): los nativos no recibían la tarjeta, ni la paleta central, ni el
formato es-UY, y rompían la coherencia visual. Estas fábricas devuelven figuras
Plotly listas para `st.plotly_chart(...)`, reemplazando a los nativos.

Pura: depende solo de plotly + pandas + constants (sin streamlit) → testeable.
"""
import pandas as pd
import plotly.graph_objects as go

from constants import COLOR_PAIS, PLOTLY_TEMPLATE

PRIMARY = "#0B5394"   # acento institucional (coherente con ui.PRIMARY)
GRID = "#EEF1F5"      # gridline sutil (coherente con el sistema de diseño)

# Paleta cualitativa de respaldo (CB-safe, Okabe-Ito) para series sin color propio.
_QUALI = ["#0B5394", "#E69F00", "#009E73", "#CC79A7", "#56B4E9", "#D55E00", "#7F7F7F"]


def estilizar(fig, **kw):
    """Plantilla limpia (plotly_white) + separadores es-UY + tipografía Inter.

    Fuente ÚNICA de estilo de figuras: `app.estilo()` delega aquí para que cada
    figura del dashboard (las nativas migradas y las que ya eran Plotly) comparta
    exactamente la misma apariencia. `separators=",."` ⇒ decimal "," y miles "."
    en hovers y ejes (locale es-UY).
    """
    # NOTA: no fijar `title_font` acá. Si una figura no tiene `title.text`, definir
    # solo la fuente del título crea un objeto title vacío que Plotly.js renderiza
    # como el literal "undefined". Las figuras con título lo heredan de `font`.
    fig.update_layout(
        template=PLOTLY_TEMPLATE, separators=",.",
        margin=dict(l=10, r=10, t=50, b=10),
        font=dict(family="Inter, 'Segoe UI', sans-serif", size=13, color="#1F2937"),
        hoverlabel=dict(font_family="Inter, sans-serif", font_size=12),
        plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
    )
    fig.update_xaxes(showgrid=False, zeroline=False, linecolor="#E5E9F0", ticks="outside",
                     tickcolor="#E5E9F0")
    fig.update_yaxes(showgrid=True, gridcolor=GRID, zeroline=False)
    if kw:
        fig.update_layout(**kw)
    return fig


def _df(data):
    """Normaliza una Serie a DataFrame de una columna (preserva el nombre)."""
    if isinstance(data, pd.Series):
        return data.to_frame(name=data.name if data.name is not None else "valor")
    return data


def _colores(cols, color):
    """Resuelve el color de cada columna: str | lista | dict | None (auto)."""
    cols = [str(c) for c in cols]
    if isinstance(color, str):
        return {c: color for c in cols}
    if isinstance(color, dict):
        return {c: color.get(c, PRIMARY) for c in cols}
    if isinstance(color, (list, tuple)):
        return {c: color[i % len(color)] for i, c in enumerate(cols)}
    if all(c in COLOR_PAIS for c in cols):          # columnas = países → su paleta
        return {c: COLOR_PAIS[c] for c in cols}
    return {c: _QUALI[i % len(_QUALI)] for i, c in enumerate(cols)}


def barras(data, *, color=None, horizontal=False, height=320,
           x_title="", y_title="", barmode="group", text=False, **kw):
    """Figura de barras estilizada que reemplaza a `st.bar_chart`.

    `data` puede ser una Serie (una sola serie) o un DataFrame (una barra por
    columna, agrupadas). El índice va al eje de categorías. `color` admite str
    (un color), lista (por columna), dict (por nombre) o None (por país si el
    índice/columnas son países; si no, paleta cualitativa). Con `horizontal=True`
    el índice va al eje Y (útil para etiquetas largas: regiones, estados de clima).
    """
    df = _df(data)
    cats = [str(i) for i in df.index]
    single = df.shape[1] == 1
    fig = go.Figure()

    # Caso frecuente: una sola serie cuyo índice son países → cada barra su color.
    if single and color is None and len(cats) and all(c in COLOR_PAIS for c in cats):
        col = df.columns[0]
        _barra(fig, cats, df[col].tolist(), name=str(col),
               color=[COLOR_PAIS[c] for c in cats], horizontal=horizontal,
               showlegend=False, text=text)
    else:
        cmap = _colores(df.columns, color)
        for col in df.columns:
            _barra(fig, cats, df[col].tolist(), name=str(col), color=cmap[str(col)],
                   horizontal=horizontal, showlegend=not single, text=text)

    estilizar(fig, height=height, barmode=barmode, bargap=0.22, **kw)
    fig.update_layout(
        xaxis_title=(y_title if horizontal else x_title),
        yaxis_title=(x_title if horizontal else y_title),
        showlegend=not single,
    )
    return fig


def _barra(fig, cats, vals, *, name, color, horizontal, showlegend, text):
    """Agrega una traza Bar (orientación V/H) con hover es-UY."""
    txt = [f"{v:,.1f}" if v is not None else "" for v in vals] if text else None
    common = dict(name=name, marker_color=color, showlegend=showlegend,
                  marker_line_width=0, text=txt,
                  textposition="outside" if text else "none",
                  textfont=dict(size=11))
    if horizontal:
        fig.add_trace(go.Bar(
            y=cats, x=vals, orientation="h",
            hovertemplate=f"<b>%{{y}}</b><br>{name}: %{{x:,.2f}}<extra></extra>", **common))
    else:
        fig.add_trace(go.Bar(
            x=cats, y=vals,
            hovertemplate=f"<b>%{{x}}</b><br>{name}: %{{y:,.2f}}<extra></extra>", **common))


def lineas(data, *, color=None, height=360, x_title="", y_title="", markers=True, **kw):
    """Figura de líneas estilizada que reemplaza a `st.line_chart`.

    `data` es un DataFrame (una línea por columna; el índice va al eje X) o una
    Serie. `color` se resuelve igual que en `barras` (por país si las columnas
    son países).
    """
    df = _df(data)
    cmap = _colores(df.columns, color)
    mode = "lines+markers" if markers else "lines"
    fig = go.Figure()
    for col in df.columns:
        fig.add_trace(go.Scatter(
            x=list(df.index), y=df[col].tolist(), mode=mode, name=str(col),
            line=dict(color=cmap[str(col)], width=2.6), marker=dict(size=6),
            hovertemplate=f"%{{x}}<br>{col}: %{{y:,.2f}}<extra></extra>"))
    estilizar(fig, height=height, xaxis_title=x_title, yaxis_title=y_title,
              showlegend=df.shape[1] > 1, **kw)
    return fig
