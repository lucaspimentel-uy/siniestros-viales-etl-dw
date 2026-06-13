# Changelog del Dashboard — Hito M7

**Proyecto LIDIA · UTEC ITR Norte 2026** · branch `feature/m7-dashboard`
Estado de datos: **9.266.912 registros** (UY 224.694 · BR 8.371.800 · ES 670.418).
Motor: PostgreSQL 15 + MongoDB 6 (Docker), Streamlit + Plotly + pydeck.

Este documento se cita en **§4.2.8** del informe. Resume los bugs corregidos, las
mejoras estéticas, las decisiones de caché/pre-agregación y la estructura final de
páginas del dashboard. Todas las mediciones se obtuvieron con `streamlit.testing.v1.AppTest`
renderizando cada página contra la base de producción.

---

## 1. Cero errores en runtime (Objetivo 1) · commit `8ad9c6b`

Se navegaron las 8 páginas existentes y se corrigió todo traceback/warning:

| # | Severidad | Página | Bug | Fix |
|---|---|---|---|---|
| B1 | 🔴 Crash | Resumen | `st.bar_chart(color=COLORES)` pasaba 4 colores a un gráfico de 3 columnas → `StreamlitAPIException` (la portada renderizaba como caja de error). | 3 colores para 3 columnas. |
| B6 | 🔴 Crash | Gravedad | Mismo error: "% fatales por día y país" pasaba `color=["#C00000"]` (1) a 3 columnas (países). | Se quita el color forzado en gráficos descompuestos por país. |
| B2 | 🔴 Correctitud | Gravedad (Q3) | `GROUP BY u.pais, hora` agrupaba por la columna `a.hora TIME` en vez del entero de hora → **1488 filas** por minuto en lugar de 24; el gráfico salía mal. | `GROUP BY u.pais, EXTRACT(HOUR FROM a.hora)` → 24 filas. |
| B3 | 🟡 Warning ×N | global | `pd.read_sql` sobre conexión psycopg2 cruda lanzaba `UserWarning` en cada query. | Engine SQLAlchemy cacheado (`get_engine`, `st.cache_resource`); params `%(name)s`→`:name`. Se mantiene `max_parallel_workers_per_gather=0`. |
| B4 | 🟡 Frágil | Evolución | Bloque "Impacto Pandemia" duplicado: `st.columns(len(df))` crasheaba con DF vacío. | Eliminado (Q10 vive en su página); puntero informativo. |
| B5 | 🟡 Perf | Geográfica | El mapa traía todos los puntos del país-año sin límite. | `LIMIT 50000` (muestra). |

**Resultado:** las 8 páginas → *ALL PASS* (sin tracebacks ni cajas de error).
Se agregó `SQLAlchemy==2.0.36` a `dashboard/requirements.txt` (compatible con la
imagen Python 3.11 y con el host 3.13).

---

## 2. Cobertura completa Q1–Q10 (Objetivo 2) · commits `b8957dc`, `7808877`

- **Q7 — Tipos de Siniestro**: nueva página con visualización propia (barras
  horizontales por país, top-N configurable). Decodifica los **códigos numéricos
  DGT** de España y documenta las limitaciones (BR ≈31 % sin clasificar; vocabularios
  no homologados entre fuentes, §4.3.7).
- **Q9 — Consulta MongoDB (geoespacial)**: la página demuestra 2dsphere "en acción"
  con selector de área metropolitana (Montevideo / São Paulo / Madrid) + radio,
  consulta `$geoWithin`/`$centerSphere` con el pipeline visible, mapa pydeck de los
  puntos por gravedad, `$geoNear` de cercanía cuando el índice es utilizable, y la
  cobertura geoespacial por país (UY 100 % · BR 33,8 % · ES 0 %). Ver §Q9 abajo.
- **Q10 — toggle "Brasil baseline solo-2019"**: corrige el artefacto de cobertura
  parcial de RENAEST 2018 (§4.3.1). Verificado: el índice de disrupción de Brasil
  2020 pasa de **+4,3 %** (avg 2018–2019) a **−10,0 %** (solo-2019), alineándose con
  la caída de UY/ES; Uruguay y España conservan el promedio 2018–2019.
- **Fix ETL** (`loader_mongo.py`, `main_por_pais.py`): la carga país-por-país
  dropeaba la colección y nunca recreaba los índices (la colección viva quedó solo
  con `_id_`). Se añadió `crear_indices()` idempotente (pais, fecha, pais+fecha,
  gravedad, tipo, **2dsphere**) invocada tras la carga.

---

## 3. Indicador macro WHO — Alcohol (Objetivo 3) · commit `9220929`

Nueva página que cruza `proyecto.indicador_who` (SA_0000001688, litros de alcohol
puro per cápita) con la tasa de fatalidad por país-año (2018–2022):
- serie temporal de consumo por país (3 líneas),
- scatter alcohol (X) vs % fatal (Y), un punto por país-año, color por país, año en tooltip,
- tabla de los 15 pares país-año,
- **caveat obligatorio al pie**: *"Correlación ecológica país-año, no inferencia causal
  individual. Subconjunto reducido (15 pares país-año, 2018–2022)."*

---

## 4. Rendimiento percibido (Objetivo 4) · commit `cc45fe0`

Las consultas analíticas tardaban **15–105 s** sobre 9,26 M filas (§4.2.6), lo que
bloqueaba la defensa en vivo. Dos capas combinadas:

### 4.1 Caché de aplicación
- `@st.cache_data(ttl=3600, show_spinner=…)` sobre `query()` → toda consulta SQL se
  cachea 1 h y muestra spinner en cada *cache-miss*. Las navegaciones repetidas son
  instantáneas.
- Cliente Mongo reutilizable (`get_mongo`, `st.cache_resource`) + `mongo_agg()`
  cacheado para las agregaciones NoSQL estáticas.

### 4.2 Pre-agregación en PostgreSQL — `sql/vistas_dashboard.sql`
Se crearon **8 vistas materializadas** (con índice UNIQUE para `REFRESH … CONCURRENTLY`
y `GRANT SELECT` al rol `lector`):

| Vista | Grano | Sirve |
|---|---|---|
| `mv_acc_anio_pais` | país × año (+ buckets gravedad, con_coords, con_clima) | Resumen, Q1, Q2, Q10, WHO, Calidad |
| `mv_acc_mes_pais` | país × mes | Q5 |
| `mv_acc_dia_pais` | país × día de semana | Q4 |
| `mv_acc_hora_pais` | país × hora | Q3 |
| `mv_acc_tipo_pais` | país × tipo | Q7 |
| `mv_acc_region_pais` | país × región | Q6 |
| `mv_acc_clima_lluvia` | país × lluvia/seco | Q8 |
| `mv_acc_clima_estado` | país × estado climático | Q8 |

Todas las consultas analíticas se reapuntaron a las matviews. **No son matview** (siguen
sobre datos base): el mapa de puntos crudos (Geográfica, necesita lat/lon por fila) y
las geoconsultas/agregaciones de MongoDB.

> **Refresco:** tras cada carga ETL ejecutar los `REFRESH MATERIALIZED VIEW CONCURRENTLY`
> del final de `sql/vistas_dashboard.sql`. Las matviews son creadas por el admin/ETL; el
> dashboard (rol `lector`, solo lectura) sólo las consulta.

### 4.3 Tiempos medidos (cold load, primera carga de cada página)

| Página | Antes | Después | Fuente del dato post |
|---|---:|---:|---|
| Resumen | ~24 s | **0,3 s** | matview |
| Evolución | ~65 s | **0,8 s** | matview |
| Comparativa | ~74 s | **0,5 s** | matview |
| Gravedad | ~64 s | **0,5 s** | matview |
| Tipos (Q7) | ~20 s | **0,4 s** | matview |
| Climático | ~62 s | **0,4 s** | matview |
| COVID (Q10) | ~105 s | **0,5 s** | matview |
| WHO | ~59 s | **0,3 s** | matview |
| Calidad | — | **0,4 s** | matview |
| Geográfica | — | **~6 s** | mapa: 50k puntos crudos |
| MongoDB | — | **~43 s** | agregaciones NoSQL sobre 9,26 M |

---

## 5. Estética y jerarquía (Objetivo 5) · commit `7d82db4`

- **Paleta de severidad consistente** en todas las visualizaciones de gravedad:
  `fatal #C00000 · grave #ED7D31 · leve #FFD700 · solo_danos #70AD47`.
- `layout="wide"` en todo el dashboard; KPIs arriba (`st.metric`) y gráfico principal debajo.
- **Filtro de país persistente entre páginas** vía `st.session_state`: los selectbox de
  las páginas de detalle comparten el widget `key="pais_sel"` con opciones unificadas
  `[Uruguay, Brasil, España]`, por lo que la selección se mantiene al navegar. Feedback
  del país activo en el sidebar.
- **Nota de fuente + limitación** por página (p. ej. Geográfica: "cobertura geoespacial
  = 33,0 %; ES sin coordenadas directas"; Gravedad: "BR `grave`=NULL").

> **Decisión de diseño (conservadora):** los filtros se mantienen *inline* por página con
> key compartida para la persistencia, en lugar de moverse a un panel único de sidebar,
> para no reestructurar el layout existente de cada página. **A evaluar** si se prefiere
> un panel de filtros global en el sidebar.

---

## 6. Transparencia de calidad (Objetivo 6) · commit `cccc477`

Nueva página **Calidad & Cobertura** (rúbrica D5): KPIs de completitud (% coords, %
clima, % gravedad), cobertura por país en barras + tabla con `n` por país, distribución
de gravedad por categoría y país, y las limitaciones documentadas en pantalla
(BR `grave`=NULL y ≈31 % tipos sin clasificar; ES 0 % coords y 0 % `solo_danos`;
clima parcial UY 7,0 % · BR 0,5 % · ES 0 %). Se sirve desde `mv_acc_anio_pais`.

---

## Q9 — Nota sobre el índice 2dsphere (PENDIENTE de investigación) · commit `c37e8c5`

El índice `ix_coord_2dsphere` se creó sobre la colección viva (build completo, ~3 M
entradas), **pero el planificador de MongoDB no lo utiliza** en este entorno:
`$geoWithin` cae a *collection scan* (`explain` → `COLLSCAN`) y `$near`/`$geoNear`
fallan con *"unable to find index for $geoNear query"*. Se descartó:
- **timing de build** (0 builds activos al probar),
- **versión del índice** (fallan igual `2dsphereIndexVersion` 3 y 2),
- **geometría inválida** (coordenadas UY en rango válido; el build no falló).

**Impacto en el dashboard:** ninguno bloqueante. La página Q9 prueba la **usabilidad
real** del índice con un `$near` acotado y degrada con elegancia: `$geoWithin` devuelve
resultados geoespaciales correctos (por collection scan) con el mapa y el pipeline
visibles; `$geoNear` se oculta y se informa el estado "No utilizable". 

**Hipótesis a evaluar (equipo):** posible incompatibilidad del índice geoespacial con el
*replica set* del contenedor cuando el nodo primario original (node0) está caído y otro
nodo fue electo primario; o una particularidad del subconjunto de coordenadas de Brasil.
Próximos pasos sugeridos: reproducir en un Mongo *standalone* limpio con los mismos datos,
validar rango de todas las coordenadas, y probar un índice parcial.

---

## Estructura final de páginas (11 secciones)

1. 🏠 **Resumen General** — KPIs + tasas/100k + distribución de gravedad (SQL).
2. 📈 **Evolución Temporal** — Q1 (tasa anual), Q2 (variación interanual), Q5 (estacional).
3. 🌍 **Comparativa por País** — Q4 (mortalidad), Q2 (% fatal anual), Q4 (día).
4. ⚠️ **Distribución de Gravedad** — Q2 (gravedad×país), Q3 (hora), Q4 (día).
5. 🚗 **Tipos de Siniestro** — Q7 (con decodificación DGT).
6. 🗺️ **Distribución Geográfica** — Q6 (top regiones) + mapa pydeck.
7. 🌤️ **Análisis Climático** — Q8 (lluvia/estado vs % fatal) + cobertura.
8. 🦠 **Impacto COVID-19** — Q10 (disrupción, gravedad por período, toggle BR solo-2019).
9. 🍷 **Indicador WHO — Alcohol** — alcohol per cápita vs % fatal (2018–2022).
10. 🗄️ **Consulta MongoDB** — Q9 geoespacial ($geoWithin/$geoNear) + agregaciones NoSQL.
11. ✅ **Calidad & Cobertura** — transparencia de completitud por fuente.

---

## Capturas sugeridas para el Anexo F (una por página, en orden)

| # | Captura | Qué mostrar |
|---|---|---|
| F-1 | Resumen General | KPIs arriba + barras tasa/100k + nota de limitación al pie. |
| F-2 | Evolución Temporal | Líneas de tasa anual por país (caída 2020 visible). |
| F-3 | Comparativa por País | % fatal por país (Brasil más alto) + día de semana. |
| F-4 | Distribución de Gravedad | Gravedad×país con la paleta + aviso "BR grave=NULL". |
| F-5 | Tipos de Siniestro | Barras horizontales con códigos DGT decodificados (España). |
| F-6 | Distribución Geográfica | Mapa pydeck (p. ej. Uruguay 2024) + nota de cobertura 33 %. |
| F-7 | Análisis Climático | % fatal lluvia vs seco + tabla de cobertura climática. |
| F-8 | Impacto COVID-19 | Índice de disrupción **con el toggle de Brasil activado** (mostrar el cambio +4,3 %→−10,0 %). |
| F-9 | Indicador WHO | Scatter alcohol vs % fatal + caveat obligatorio al pie. |
| F-10 | Consulta MongoDB | Mapa $geoWithin de Montevideo + pipeline + KPIs de cobertura. |
| F-11 | Calidad & Cobertura | KPIs de completitud + barras de cobertura por país. |

---

## Rediseño visual de la interfaz (M7+)

Se rediseñó por completo el "shell" de la aplicación (antes era el chrome de Streamlit
por defecto), manteniendo intactos contenido, consultas y las 11 secciones:

- **Sistema de diseño** (`dashboard/ui.py`, `inject_css()`): BI corporativo claro —
  fuente Inter, fondo gris claro, acento institucional `#0B5394`, tarjetas KPI con
  sombra y borde de acento, charts/tablas como *cards*, jerarquía de subtítulos y
  blockquotes para las preguntas. Se oculta el chrome de Streamlit (header, toolbar,
  menú, footer) por `data-testid` estables (válidos en 1.35 y 1.58).
- **Navegación**: barra **superior horizontal** (`streamlit-option-menu`, pin `0.3.6`
  compatible con streamlit 1.35) con iconos; reemplaza la sidebar `st.radio`. La info de
  marca/población/fuentes pasó a un **footer**.
- **Hero header** por sección (banner azul con título + la pregunta Qx).
- **KPIs**: tarjetas con delta semántico (verde = baja siniestralidad, rojo = sube).

Verificado con AppTest contra la BD viva (navbar monkeypatcheado por sección): 10/10
páginas SQL OK; Q9 degrada por Mongo no alcanzable (infra). Capturas del rediseño en
`docs/capturas/figura_NN_*.png` (Anexo F), tomadas con Playwright sobre el servidor real.

---

## Confirmación

Las **11 páginas** levantan sin error (verificado con AppTest: *RESULT: ALL PASS*).
Credenciales en `.env` vía `python-dotenv`; el dashboard usa el rol de solo lectura
`dashboard_user`. `max_parallel_workers_per_gather=0` se mantiene por la restricción de
`/dev/shm` del entorno Docker.
