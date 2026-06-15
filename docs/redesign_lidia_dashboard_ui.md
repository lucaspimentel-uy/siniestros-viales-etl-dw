# Rediseño de la UI — Dashboard LIDIA (Siniestros Viales)

**Proyecto LIDIA · UTEC ITR Norte 2026** · branch `feature/m7-dashboard`
**Última actualización:** 2026-06-14

> Documento de trabajo del rediseño visual del dashboard Streamlit. Resume el objetivo,
> las decisiones de diseño, la implementación, el despliegue en Docker y la verificación.
> Complementa `docs/dashboard_changelog.md` (citado en §4.2.8 del informe) y
> `docs/trazabilidad_dashboard.md`.

---

## 1. Contexto y objetivo

Tras pulir las visualizaciones (charts, KPIs, notas de limitación y vocabulario de
gravedad homologado), **el "shell" de la aplicación seguía siendo el de Streamlit por
defecto**: lo único custom era `layout="wide"` y la navegación era un `st.radio` en la
sidebar, sin CSS propio. La página "se veía igual" pese a las mejoras de datos.

**Objetivo:** rediseño visual **completo** del dashboard, manteniendo intactos el
contenido, las consultas y la estructura de las 11 secciones (solo reestilizar).

---

## 2. Decisiones de diseño (acordadas con el usuario)

| Eje | Decisión |
|-----|----------|
| **Estética** | **BI corporativo claro**: hero header, KPIs como tarjetas, fondo claro, acento azul `#0B5394`, tipografía sans nítida (Inter). |
| **Navegación** | **Barra superior horizontal** (navbar) que libera el ancho completo; reemplaza la sidebar `st.radio`. |
| **Stack** | Permitir **libs de UI livianas** sin subir la versión de Streamlit (sigue `streamlit==1.35.0` en la imagen Docker). Se usa `streamlit-option-menu`. |
| **Organización** | **Mantener** las 11 secciones y su orden; no mover contenido entre páginas. |

**Restricciones respetadas**
- No se tocaron consultas SQL, lógica de datos ni el ETL (solo capa de presentación).
- Se mantiene `use_container_width=True` (la imagen Docker fija streamlit 1.35.0; `width=`
  no existe ahí).
- Compatibilidad doble: host de dev = streamlit 1.58, imagen Docker = 1.35.0.

---

## 3. Arquitectura de la solución

### 3.1 Nuevo módulo `dashboard/ui.py` (capa de shell visual)
Centraliza el "marco" de la interfaz (no los datos). Importa la paleta desde
`dashboard/constants.py` para no duplicar colores. Sin APIs nuevas de Streamlit.

| Función | Rol |
|---------|-----|
| `inject_css()` | Inyecta el sistema de diseño (string `CSS`) una vez por render. |
| `hero(titulo, subtitulo)` | Banner de encabezado por sección (reemplaza `st.title`+caption). |
| `render_navbar(items, icons, key)` | Navbar horizontal con `streamlit-option-menu`; devuelve la etiqueta elegida. |
| `footer()` | Footer con marca, población de referencia y fuentes (lo que estaba en la sidebar). |

El **sistema de diseño** (`CSS`) incluye:
- Fuente **Inter** (Google Fonts) aplicada globalmente.
- Variables CSS con la paleta (`--primary:#0B5394`, fondos, texto, severidades).
- **Ocultado del chrome de Streamlit** por `data-testid` estables (válidos en 1.35 y 1.58):
  `stHeader`, `stToolbar`, `stDecoration`, `#MainMenu`, `footer`, y la sidebar.
- Hero (`.lidia-hero`), tarjetas KPI (estiliza el contenedor con borde que envuelve cada
  `st.metric`), charts/tablas como *cards*, jerarquía de subtítulos y blockquotes de las
  preguntas Qx, y footer.

### 3.2 Cambios en `dashboard/app.py` (mínimos, sin tocar las 11 ramas)
- `st.set_page_config(..., initial_sidebar_state="collapsed")` + `ui.inject_css()`.
- La sidebar `st.radio` se reemplaza por la **navbar superior**. Un dict `NAV` mapea
  **etiqueta corta → etiqueta canónica** (la que usan las 11 ramas `if pagina == "…"`),
  por lo que **el dispatch no cambió**:

  ```python
  NAV = {"Resumen": "🏠 Resumen General", "Evolución": "📈 Evolución Temporal", …}
  NAV_ICONS = ["house", "graph-up", "globe-americas", …]   # iconos bootstrap
  pagina = NAV[ui.render_navbar(NAV.keys(), icons=NAV_ICONS)]
  ```
- `header()` ahora delega en `ui.hero()` → restila las 11 secciones a la vez.
- La info de marca/población/fuentes baja a `ui.footer()`.
- El filtro de país persistente (`key="pais_sel"`) se muestra como caption bajo el navbar.

### 3.3 KPIs con delta semántico (base del rediseño)
Los KPIs son tarjetas (`st.container(border=True)` + `st.metric`) con **delta semántico**:
en siniestralidad **bajar es bueno** → `delta_color="inverse"` (verde = baja, rojo = sube).
La flecha y el signo +/− son canales **no cromáticos** (no se depende solo del color).
Ejemplos: Resumen "Siniestros 2024" (−27.926 vs 2023, verde) y COVID-19 "Choque 2020"
por país (UY −14,9 % · BR +4,3 % · ES −29,3 %).

---

## 4. Dependencia y compatibilidad

`dashboard/requirements.txt` agrega **`streamlit-option-menu==0.3.6`**.

> ⚠️ **Pin clave:** la versión `0.4.0` declara `streamlit>=1.36` y rompería el pin
> `streamlit==1.35.0` de la imagen Docker. La `0.3.6` declara `Requires: streamlit`
> (sin floor) → compatible con 1.35 e importa OK en el host (1.58).

---

## 5. Despliegue en Docker

### 5.1 Fix necesario: montar `config.py` en el contenedor
La imagen `dashboard` se construye con build context `./dashboard`, por lo que `config.py`
(en la raíz) **no entra en la imagen** → `from config import …` daba `ModuleNotFoundError`
**dentro del contenedor** (la imagen vieja estaba rota en ese import; `Up`/health 200 **no**
implica que el script de Streamlit corra).

**Solución** en `docker-compose.yml` (servicio `dashboard`, sección `volumes`):
```yaml
    volumes:
      - ./config.py:/app/config.py:ro
      - ./.streamlit/config.toml:/app/.streamlit/config.toml:ro
```
`constants.py` y `ui.py` sí entran (están en `./dashboard`). Las variables de entorno las
inyecta `docker-compose` (config.py usa `override=False`, así que el entorno manda).

### 5.2 Rebuild y recreación
```bash
docker compose build dashboard            # pip reinstala todo (~510 s) + option-menu
docker compose up -d --no-deps --force-recreate dashboard
```
Resultado: contenedor `siniestros_dashboard` en `http://localhost:8501` con el rediseño.

### 5.3 Bridge Mongo 27018 (para pruebas desde el host)
Contenedor `claude_mongo_bridge` (socat) en la red `proyectoingenieriadedatos_siniestros_net`:
```bash
docker run -d --name claude_mongo_bridge \
  --network proyectoingenieriadedatos_siniestros_net \
  -p 127.0.0.1:27018:27018 \
  alpine/socat tcp-listen:27018,fork,reuseaddr tcp-connect:mongodb:27017
```
- Primario actual del replica set `siniestros-rs`: **`mongodb` (node0)**, también publicado
  en `127.0.0.1:27017`.
- URI de lectura desde el host:
  `mongodb://dashboard_mongo:<pass>@127.0.0.1:27018/?authSource=siniestros_nosql&directConnection=true`
- Es un contenedor de **test** (no versionado). Quitar con `docker rm -f claude_mongo_bridge`.

---

## 6. Verificación

| Check | Resultado |
|-------|-----------|
| `ruff check dashboard/` | Limpio (ruff.toml ignora E402 del bootstrap). |
| **AppTest** contra PG vivo | 10/10 páginas SQL **sin excepción de código**. Como `option_menu` es componente custom (en AppTest devuelve el `default_index`), se navega monkeypatcheando `ui.render_navbar` por sección. |
| **Render en contenedor** (`:8501`) | Rediseño OK por Playwright; **Q9 opera contra el replica set interno** — 2dsphere "Operativo ✅", `$geoWithin` → 26.435 siniestros a 5 km de Montevideo + mapa. |
| **Datos** | Total 9.266.912 (exacto); cobertura geoespacial 33,0 %. |

---

## 7. Commits del rediseño

| Commit | Descripción |
|--------|-------------|
| `32562d4` | `chore(deps)`: streamlit-option-menu 0.3.6 para el navbar. |
| `f510ed7` | `feat(dashboard)`: sistema de diseño CSS + módulo `ui.py` (shell visual). |
| `cc0f983` | `feat(dashboard)`: navbar superior + hero reemplazan la sidebar. |
| `14b3d78` | `docs(dashboard)`: capturas del rediseño (Anexo F) + nota en changelog. |
| `7cb7654` | `fix(docker)`: montar `config.py` y el tema en el contenedor + captura Q9. |

> El KPI con delta semántico se introdujo en el commit previo `8ad9efd`
> (`style(dashboard)`), base de la estética de tarjetas usada por el rediseño.

---

## 8. Archivos creados / modificados

- **Creado** `dashboard/ui.py` (153 líneas) — CSS + `inject_css`/`hero`/`render_navbar`/`footer`.
- **Modificado** `dashboard/app.py` (1296 líneas) — page config, navbar, `header()`→hero, footer.
- **Modificado** `dashboard/requirements.txt` — `streamlit-option-menu==0.3.6`.
- **Modificado** `docker-compose.yml` — volúmenes `config.py` + `config.toml` en `dashboard`.
- **Modificado** `docs/dashboard_changelog.md` — sección "Rediseño visual de la interfaz".
- **Creadas** `docs/capturas/figura_01..11_*.png` — set para el Anexo F.
- (Reutilizado) `dashboard/constants.py` — paleta/etiquetas/formato es-UY (fuente única).

---

## 9. Capturas (Anexo F)

`docs/capturas/` (1440×1000 @2x, tomadas con Playwright sobre el servidor real):

| Archivo | Sección |
|---------|---------|
| `figura_01_resumen.png`     | Resumen General |
| `figura_02_evolucion.png`   | Evolución Temporal (Q1/Q5) |
| `figura_03_comparativa.png` | Comparativa por País |
| `figura_04_gravedad.png`    | Distribución de Gravedad |
| `figura_05_tipos.png`       | Tipos de Siniestro (Q7) |
| `figura_06_geografica.png`  | Distribución Geográfica (Q6) |
| `figura_07_clima.png`       | Análisis Climático (Q8) |
| `figura_08_covid.png`       | Impacto COVID-19 (Q10) |
| `figura_09_who.png`         | Indicador WHO — Alcohol |
| `figura_10_calidad.png`     | Calidad & Cobertura |
| `figura_11_mongodb.png`     | Consulta MongoDB (Q9) — tomada del contenedor |

---

## 10. Notas y pendientes

- **Rebuild de Docker requerido** ante cambios en `dashboard/requirements.txt`.
- El bridge `claude_mongo_bridge` es de test (runtime, no versionado); queda corriendo.
- Selectores de ocultado de chrome por `data-testid`: estables en 1.35 y 1.58.
- 11 ítems en navbar horizontal: etiquetas cortas + iconos + `flex-wrap` (cae a 2 filas si
  no entran), sin reducir el número de secciones.
- Opcional: uniformar el Anexo F tomando todas las capturas desde el contenedor (`:8501`).

---

## 11. Segunda iteración visual (2026-06-14)

Cuatro mejoras de presentación acordadas con el usuario, iterando sobre el sistema de
diseño existente. **Capa de presentación únicamente**: no se tocaron consultas SQL,
lógica de datos, ETL ni las 11 ramas de dispatch (`if pagina == "…"`). Sin dependencias
nuevas (Plotly ya estaba; el formato de tablas usa `pandas.Styler` **sin matplotlib**), por
lo que **no se fuerza** un rebuild por requirements; basta un rebuild cacheado para refrescar
el código copiado a la imagen.

### 11.1 Unificación de charts nativos → Plotly (`dashboard/charts.py`)
Antes convivían figuras Plotly estilizadas con ~20 `st.bar_chart`/`st.line_chart` **nativos**
(Vega-Lite) que no recibían tarjeta, ni la paleta central, ni el formato es-UY. Nuevo módulo
**puro** `charts.py` (plotly + constants, sin streamlit → testeable):

| Función | Rol |
|---------|-----|
| `estilizar(fig, **kw)` | Fuente ÚNICA de estilo de figuras (plotly_white, `separators=",."`, Inter, gridlines sutiles). `app.estilo()` ahora delega aquí. |
| `barras(data, …)` | Reemplaza `st.bar_chart`. Acepta Serie o DataFrame; color por país/severidad/lista/dict o auto; soporta `horizontal=True`. |
| `lineas(data, …)` | Reemplaza `st.line_chart`. |

Los 20 charts nativos se migraron. Regiones (Q6) y estados de clima (Q8) pasaron a **barras
horizontales** para que las etiquetas largas sean legibles.

### 11.2 Refinamiento del shell (`dashboard/ui.py`, solo CSS/estilos)
Hero con gradiente + brillo decorativo y tipografía más firme; navbar con borde, hover y
sombra en el ítem activo; tarjetas KPI con elevación en hover, valor en `tabular-nums` y delta
legible; charts/tablas/mapas como tarjetas coherentes; scrollbar, separadores, etiquetas de
widgets, alertas y blockquotes alineados a la paleta. Selectores por `data-testid` estables
(1.35 y 1.58). `streamlit-option-menu` sigue en **0.3.6**.

### 11.3 Tarjetas KPI con icono
`kpi()` acepta `icon` (emoji **redundante**, nunca canal único); aplicado a los 4 KPIs del
Resumen (🚗 ⚠️ 🗓️ 📉). El delta semántico (`delta_color="inverse"`) se mantiene.

### 11.4 Tablas con formato es-UY (`tabla()`)
Nuevo helper que unifica las ~15 tablas: enteros con separador de miles es-UY
("1.234.567") y floats con 2 decimales ("0,34") vía `pandas.Styler` **sin matplotlib**; las
columnas de año se muestran **sin** separador (heurística rango 1900–2100); resaltado
condicional opcional del peor `% Fatal` (Resumen/Comparativa/Geográfica). Degrada a
`st.dataframe` plano si el Styler fallara.

### 11.5 Commits
| Commit | Descripción |
|--------|-------------|
| `22d1edf` | `feat(dashboard)`: unificar charts nativos a Plotly (`charts.py`). |
| `8a26273` | `feat(dashboard)`: refinar sistema de diseño (hero/navbar/footer/tarjetas). |
| `131c7cf` | `feat(dashboard)`: tarjetas KPI con icono + tablas es-UY (`tabla()`). |
| `6906d27` | `fix(dashboard)`: no pasar `height=None` a `st.dataframe` en `tabla()`. |
| `4fd91bf` | `fix(dashboard)`: estado vacío robusto en página WHO/Alcohol. |
| `685c512` | `fix(dashboard)`: eliminar título "undefined" en figuras Plotly sin título. |

### 11.6 Verificación — Fase 1 cerrada ✅
- `ruff check dashboard/` → **limpio**.
- `charts.py` y la lógica de `tabla()` (Styler) → **probadas en aislamiento** (sin DB).
- **AppTest 11/11** (host, `tests/apptest_dashboard.py`, navbar monkeypatcheado) contra PG con
  matviews refrescadas (total 9.266.565: BR 8.371.800 · ES 670.418 · UY 224.347).
- **Render real `:8501`** (Playwright, rebuild cacheado del contenedor): navbar + hero +
  tarjetas KPI con icono/delta/es-UY + charts Plotly con paleta por país; sin errores.
- **Bugs detectados y corregidos durante la verificación:** (1) `height=None` en `tabla()`
  (AppTest); (2) `st.columns(0)` en WHO con `indicador_who` vacío → guard de estado vacío;
  (3) título "undefined" en figuras Plotly sin título (render real).
- Nota: el total local quedó en 9.266.565 (UY −347) porque la carga ETL se cortó; el server
  tiene el set completo (9.266.912).
