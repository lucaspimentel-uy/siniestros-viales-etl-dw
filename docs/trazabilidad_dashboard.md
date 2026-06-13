# Trazabilidad del Dashboard — Preguntas Q1–Q10

**Proyecto LIDIA · UTEC ITR Norte 2026** · branch `feature/m7-dashboard`
Estado de datos: **9.266.912 registros** (UY 224.694 · BR 8.371.800 · ES 670.418).
Motores: **PostgreSQL** (8 vistas materializadas `mv_acc_*` + tabla base `accidentes`)
y **MongoDB** (colección `accidentes`, geoconsultas y agregaciones nativas).

Este documento traza cada una de las **11 secciones** del dashboard
(`dashboard/app.py`, navegación por `st.radio`) hacia sus métricas, su motor de
consulta y las preguntas analíticas **Q1–Q10** que cubre, verificando que **las diez
preguntas estén cubiertas sin huecos** (incluida la página de consultas MongoDB).

---

## 1. Sección → métricas → motor → preguntas

| # | Sección | Métricas principales | Motor / fuente | Q cubiertas |
|---|---------|----------------------|----------------|-------------|
| 1 | 🏠 **Resumen General** | KPIs (total, % fatal, tasas máx./100k); tasas/100k por país; distribución % de gravedad por país; distribución global por gravedad | SQL · `mv_acc_anio_pais` | Panorama (síntesis de **Q1**, **Q2**) |
| 2 | 📈 **Evolución Temporal** | Tasa anual/100k por país (anotación COVID 2020); variación interanual %; estacionalidad mensual % intra-país | SQL · `mv_acc_anio_pais`, `mv_acc_mes_pais` (LAG) | **Q1**, **Q5** |
| 3 | 🌍 **Comparativa por País** | % fatal por país; fatales/100k; % fatal anual por país; % de siniestros por día y país | SQL · `mv_acc_anio_pais`, `mv_acc_dia_pais` | **Q2**, **Q4** |
| 4 | ⚠️ **Distribución de Gravedad** | Composición 100 % normalizada intra-país (fatal/grave/leve/solo_danos); % por hora y % fatal por hora; % por día | SQL · `mv_acc_anio_pais`, `mv_acc_hora_pais`, `mv_acc_dia_pais` | **Q2**, **Q3**, **Q4** |
| 5 | 🚗 **Tipos de Siniestro** | Top-8 tipos por país en % intra-país (+ % fatal); decodificación de códigos DGT (España) | SQL · `mv_acc_tipo_pais` | **Q7** |
| 6 | 🗺️ **Distribución Geográfica** | Top regiones por % de siniestros y % fatal; mapa de puntos por gravedad (muestra ≤50.000) | SQL · `mv_acc_region_pais` + tabla base `accidentes` (lat/lon) | **Q6** (+ apoyo geoespacial a **Q9**) |
| 7 | 🌤️ **Análisis Climático** | Cobertura climática por país; % fatal con lluvia vs. sin lluvia **con N de cada grupo**; % por estado climático | SQL · `mv_acc_anio_pais`, `mv_acc_clima_lluvia`, `mv_acc_clima_estado` (derivadas del enriquecimiento Open-Meteo cargado a PG) | **Q8** |
| 8 | 🦠 **Impacto COVID-19** | Tasa/100k por año con franja COVID; índice de disrupción vs. baseline 2018–2019 (toggle BR solo-2019); composición de gravedad por período | SQL · `mv_acc_anio_pais` | **Q10** |
| 9 | 🍷 **Indicador WHO — Alcohol** | Alcohol per cápita por país (serie); alcohol vs. % fatal (scatter país-año); tabla 2018–2022 | SQL · `mv_acc_anio_pais` ⋈ `indicador_who` (JOIN semántico país+año) | Indicador macro (complemento; rúbrica) |
| 10 | 🗄️ **Consulta MongoDB** | `$geoWithin`/`$centerSphere` por área metropolitana + mapa; `$geoNear` (si índice utilizable); `$group` de gravedad; cobertura geoespacial | **MongoDB** · colección `accidentes` (índice `2dsphere`) | **Q9** |
| 11 | ✅ **Calidad & Cobertura** | Completitud (% coords, % clima, % gravedad); cobertura por país; distribución de gravedad por país | SQL · `mv_acc_anio_pais` | Transversal (rúbrica D5) |

---

## 2. Verificación de cobertura Q1–Q10 (sin huecos)

| Q | Pregunta (CLAUDE.md §4) | Motor previsto | Sección(es) que la cubren |
|---|--------------------------|----------------|----------------------------|
| **Q1** | Evolución anual de siniestros por país + variación interanual | SQL (LAG) | 📈 Evolución Temporal · 🏠 Resumen |
| **Q2** | Distribución de gravedad homologada por país y año | SQL | ⚠️ Distribución de Gravedad · 🌍 Comparativa · 🏠 Resumen |
| **Q3** | Franjas horarias con mayor proporción | SQL | ⚠️ Distribución de Gravedad (hora 0–23) |
| **Q4** | Día de semana con mayor incidencia por país | SQL | 🌍 Comparativa · ⚠️ Distribución de Gravedad |
| **Q5** | Patrón estacional mensual | SQL | 📈 Evolución Temporal |
| **Q6** | Top regiones con más siniestros fatales por país | SQL | 🗺️ Distribución Geográfica |
| **Q7** | Tipos de siniestro predominantes (% intra-país) | SQL | 🚗 Tipos de Siniestro |
| **Q8** | Precipitación vs. volumen/gravedad en metrópolis | SQL + capa clima (Open-Meteo) | 🌤️ Análisis Climático |
| **Q9** | Distribución geoespacial en áreas metropolitanas | **NoSQL** (2dsphere) | 🗄️ Consulta MongoDB (+ mapa en 🗺️ Geográfica) |
| **Q10** | Impacto de COVID-19 en volumen y gravedad | SQL (baseline 2018–2019) | 🦠 Impacto COVID-19 |

> ✅ **Las diez preguntas Q1–Q10 quedan cubiertas.** Q9 es la única servida por el
> motor **NoSQL** (página 🗄️ Consulta MongoDB), demostrando el índice `2dsphere` y las
> agregaciones nativas. Q8 se sirve por SQL sobre matviews derivadas del
> enriquecimiento climático (Open-Meteo) persistido en PostgreSQL.

---

## 3. Capa de presentación trazable (consistencia visual)

- **Paleta de severidad** (única, color-blind safe / WCAG AA) y **etiquetas
  homologadas** centralizadas en `dashboard/constants.py`
  (`COLOR_SEVERIDAD`, `ETIQUETA_SEVERIDAD`): `fatal → Fatal`, `grave → Herido grave`,
  `leve → Herido leve`, `solo_danos → Sin víctimas (solo daños)`. La leyenda usa
  **siempre** el término homologado, nunca "ileso".
- **Tema** institucional en `.streamlit/config.toml` (primaryColor `#0B5394`).
- **Formato es-UY** (miles `.`, decimal `,`) en KPIs (`fmt_int`/`fmt_num`/`fmt_pct`) y
  en hovers/ejes Plotly (`separators=",."`).
- **Notas de limitación** que el UI comunica (también en `constants.py`):
  `NOTA_BRASIL` (grave=NULL), `NOTA_ESPANA` (sin solo_danos · 0 % coords),
  `NOTA_GEO` (cobertura geoespacial 33,0 %), `NOTA_RENAEST_2018` (subconteo 2018).

---

## 4. Notas de motor y rendimiento

- Las consultas SQL se cachean 1 h (`@st.cache_data(ttl=3600)` sobre `query()`); las
  agregaciones MongoDB vía `mongo_agg()` (cacheada) y cliente reutilizable
  (`st.cache_resource`). Conexiones a través de `config.get_mongo_client()` /
  engine SQLAlchemy del Módulo 1.
- Pre-agregación: 8 vistas materializadas `mv_acc_*` (ver `sql/vistas_dashboard.sql`);
  el mapa de puntos (🗺️ Geográfica) y las geoconsultas/agregaciones (🗄️ MongoDB)
  operan sobre datos base por requerir lat/lon o el framework NoSQL.

---

*Documento de trazabilidad del dashboard. Coherente con el changelog
`docs/dashboard_changelog.md` (§4.2.8 del informe) y las preguntas de CLAUDE.md §4.*
