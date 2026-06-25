# Handoff — 2026-06-25 · Mapas de calor (UY/BR/ES) + pulido visual + ocultar pipelines Mongo

**Proyecto LIDIA · Ecosistema de Datos Siniestros Viales UY/BR/ES · UTEC ITR Norte 2026**
**Branch:** `feature/m7-dashboard` · **Leer primero:** este archivo + memoria `project_geo_heatmaps.md`
**Reemplaza** como "leer primero" al `handoff_2026-06-24_dashboard_fixes.md` (que sigue válido para lo anterior).

> Objetivo de la sesión (pedido del equipo): (1) **mapas de calor** por área para
> Uruguay (departamentos) y Brasil (estados) en la pestaña Geográfica, con un **switch**
> calor/puntos; España queda solo coropleta. (2) Seguir **puliendo lo visual** sin
> comprometer rendimiento. (3) **Sacar los pipelines** (consultas MongoDB) de la UI por
> sugerencia del profe ("eso es más backend"). Todo verificado en vivo (incluido render
> estático de los mapas con kaleido).

---

## 1. Resumen de lo hecho (commits en `feature/m7-dashboard`)

| Commit | Tipo | Qué |
|---|---|---|
| `c9cb369` | feat(dashboard) | Mapas de calor UY/BR + switch · escala color por país + LOG · KPIs nuevos · estilo tabs · pipelines Mongo ocultos |
| `0972f8d` | fix(dashboard) | **Rebobinar GeoJSON UY/BR a winding CW** (el coropleta de UY renderizaba 1 solo depto — bug real) |

> ⚠️ **NO pusheado a `origin`** ni desplegado al server del profe (:18504). Coordinar con el equipo.

---

## 2. Mapas de calor en la pestaña Geográfica (Q6)

**Switch** (`🔥 Mapa de calor (por región)` / `📍 Puntos (coordenadas exactas)`, `st.radio`
estilizado como pills) para **Uruguay** y **Brasil**; por defecto abre en calor. **España**
queda **solo coropleta** (no tiene coordenadas a nivel de evento → sin opción de puntos).

- **Uruguay**: coropleta por los **19 departamentos**. GeoJSON `dashboard/assets/uy_departamentos.geojson`
  (geoBoundaries ADM1, id = `properties.shapeName`). Match por nombre normalizado sin acentos
  (`constants.fold_nombre`: la BD trae `' MONTEVIDEO'`, `'PAYSANDU'` sin tilde) → **19/19 casan**.
- **Brasil**: coropleta a **nivel macro-región (5)**, NO por estado. GeoJSON `br_estados.geojson`
  (click_that_hood, 27 estados, id = `properties.sigla`); cada estado se pinta con el total de
  **su** macro-región vía `constants.BR_UF_A_REGION` (UF→{Sudeste, Sul, Centro-Oeste, Nordeste,
  Norte}). **El detalle por estado NO está en el DW**: el ETL (`transformer.UF_REGIAO`) colapsa la
  UF en las 5 regiones del IBGE. Cambiarlo exigiría tocar el ETL + recargar 8,3 M filas (~horas).
  Documentado en el caption del mapa.
- **España**: choropleth por las **52 provincias** (id INE `properties.cod_prov`, `REGION_A_COD_INE`).
- Helper único **`app.coropleta()`** (look unificado de los 3 mapas).

---

## 3. Dos gotchas resueltos en los mapas (leer si se tocan los GeoJSON)

**3.1 — `fitbounds` / "se ve 1 solo departamento" = WINDING (causa real, commit `0972f8d`).**
El choropleth de **plotly usa d3-geo**, que solo renderiza bien con **anillos exteriores HORARIOS
(CW)**. `es_provincias.geojson` ya venía CW (por eso España andaba). Los nuevos de geoBoundaries (UY)
y click_that_hood (BR) venían **antihorarios (CCW)** → d3-geo interpreta 18/19 polígonos como "todo el
globo menos el polígono" = lavado casi blanco, y `fitbounds` se calcula sobre toda la esfera (Uruguay
diminuto y descentrado). **Fix:** rebobinar exteriores a CW (holes CCW). **Verificación:** se renderizó
la figura a PNG con `kaleido` (UY 19/19 deptos, BR 27/27 estados dibujan y `fitbounds` encuadra el país).
> Si se agrega otro GeoJSON al dashboard, **forzar winding CW** o el mapa saldrá en blanco.

**3.2 — Escala de color LOGARÍTMICA (sesgo por outlier).** El volumen por área es muy sesgado
(Montevideo/Madrid/São Paulo ~20× el resto). En escala lineal el mapa de UY salía "todo del mismo tono
tenue" (16/19 deptos caían bajo el 17 % de la rampa). `coropleta(log_color=True)` colorea por `log10`
con la **colorbar mostrando valores reales** (ticks 1-2-5: 2.000 · 5.000 · 10.000…). Escala teñida por
identidad de país (`constants.ESCALA_MAPA_PAIS`): **UY Blues · BR Greens · ES Purples**.

---

## 4. Pulido visual (tarea 2)

- **Franjas de KPIs** en páginas que no las tenían, reutilizando la consulta que cada página ya ejecuta
  (sin costo extra): **Comparativa** (% fatal por país: BR 2,11 % · UY 1,45 % · ES 1,40 %), **Evolución**
  (tasa /100k 2024 con Δ vs 2023: UY 855 ▲ · BR 541 ▼ · ES 205), **Gravedad** (% fatal por país),
  **Geográfica** (total · % fatal · áreas · región líder).
- **Estilo de `st.tabs`** coherente con el sistema de diseño (Inter + acento institucional). CSS aditivo y
  *seguro*: si un selector baseweb no existe en una versión vieja de Streamlit, simplemente no aplica.

---

## 5. Pipelines MongoDB ocultos (pedido del profe "es más backend")

En la página **MongoDB** se mantienen las visualizaciones P1–P7 y Q9, pero se quitó el **código visible**:
los expanders **"Ver pipeline"** (`st.json`), el **`st.code`** del `$geoNear` y los captions
**"Operadores: …"**. Header/intro reescritos para enfocar en lo analítico. Los pipelines siguen corriendo
(solo no se muestran).

---

## 6. Estado del stack y datos (LOCAL, verificado en vivo)

| Servicio | Estado | Dato |
|---|---|---|
| `siniestros_postgres` (primary) | running/healthy | 9.266.565 accidentes |
| `siniestros_postgres_standby` | running/healthy | WAL streaming |
| `siniestros_mongodb` (PRIMARY) + 2/3 | running | 9.266.565 docs · 2dsphere activo |
| `siniestros_dashboard` | running | http://localhost:8501 health `ok` |

- Mapas verificados por **render estático (kaleido)**: UY 19/19 departamentos, BR 27/27 estados, ES 52/52
  provincias; `fitbounds` correcto; contraste log legible. (`kaleido==0.2.1` se instaló en el contenedor
  solo para diagnóstico; **no** está en la imagen ni en requirements.)
- KPIs verificados contra la BD real (valores en §4).

---

## 7. Hallazgos / pendientes para la próxima sesión

- **Push a `origin` + deploy al server del profe (:18504)**: ambos **pendientes** (decisión del equipo).
- **GeoJSON con winding CW obligatorio** para el choropleth de plotly (ver §3.1). El rewind se hizo con un
  script ad-hoc (shoelace + reverse de anillos); el archivo quedó minificado (1 línea), JSON lo parsea igual.
- **Brasil a nivel estado** seguiría requiriendo recarga de ETL (UF→region); hoy es macro-región (§2).
- `kaleido` no viene en la imagen; para volver a renderizar mapas a PNG, instalarlo efímero en el contenedor.

---

## 8. Cómo verificar / reproducir

```powershell
cd "C:\Users\Lucas\Desktop\Proyecto Ingenieria de Datos"
docker compose up -d postgres mongodb mongodb2 mongodb3 ; docker compose up -d mongo-setup
docker compose up -d postgres_standby dashboard
# Dashboard: http://localhost:8501
#   Mapa de calor UY/BR -> "Geográfica" > País = Uruguay/Brasil > switch "🔥 Mapa de calor"
#   Coropleta ES        -> "Geográfica" > País = España
#   KPIs nuevos         -> "Comparativa" / "Evolución" / "Gravedad" / "Geográfica" (franja superior)
#   Sin pipelines       -> "Consulta MongoDB" (ya no hay "Ver pipeline" ni st.code)
```
Tras cambios de código o de los GeoJSON: `docker compose build dashboard ; docker compose up -d --force-recreate dashboard`
(también limpia el caché `st.cache_data`, incluido el GeoJSON cacheado). NUNCA `docker compose down -v` (borra los 9,2 M).

---
*Generado por Claude Code (sesión 2026-06-25).*
