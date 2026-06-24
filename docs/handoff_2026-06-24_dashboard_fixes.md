# Handoff — 2026-06-24 · Encoding UY + fixes de dashboard

**Proyecto LIDIA · Ecosistema de Datos Siniestros Viales UY/BR/ES · UTEC ITR Norte 2026**
**Branch:** `feature/m7-dashboard` · **Leer primero:** este archivo + memoria `project_dashboard_ui_fixes.md`
**Reemplaza** como "leer primero" al `handoff_2026-06-23_defensa.md` (que sigue válido para el guion de la defensa).

> Objetivo de la sesión: (1) verificar Q9 geoespacial, (2) estandarizar todo en UTF-8
> (sin caracteres raros), y (3) tres fixes de dashboard pedidos. Resultado: mojibake de
> Uruguay eliminado en origen vía recarga, y dashboard con Q9 corregido, doble borde KPI
> resuelto y un mapa de calor de España por provincia. Todo verificado en vivo.

---

## 1. Resumen de lo hecho (commits en `feature/m7-dashboard`)

| Commit | Tipo | Qué |
|---|---|---|
| `d65cc61` | fix(etl) | Leer CSV de UNASEV como UTF-8 + `scripts/recarga_uy.py` (recarga solo UY) |
| `434ccca` | feat(dashboard) | Choropleth España + fix Q9 slider + fix doble borde KPI |
| _(este doc)_ | docs | Handoff 2026-06-24 |

> ⚠️ La branch **NO se pusheó** esta sesión. Avisar si se quiere `git push`.

---

## 2. Encoding de Uruguay — mojibake eliminado (commit `d65cc61`)

**Diagnóstico:** `data/raw/uru_siniestros_unificado.csv` es **UTF-8 real** (`COLISIÓN` = bytes
`C3 93`), pero `etl/extract/extractor.py` `extraer_uruguay()` lo leía como `latin-1` →
doble codificación / mojibake en `tipo_accidente` (191.216 filas: `COLISIÃ\x93N`, `CAÃ\x8DDA`…)
y `municipio` (`BAÃ\x91ADO`…). **Brasil y España SÍ son latin-1 reales** → estaban limpios.
`region` UY quedó limpio porque los departamentos vienen sin tilde en la fuente.

**Arreglado:**
- `extraer_uruguay()` prueba la cadena `utf-8-sig → utf-8 → latin-1`.
- **Recarga solo de Uruguay** con `python scripts/recarga_uy.py`: borra UY en PG
  (`accidentes` id_fuente=1 + `ubicacion` pais='Uruguay') y en Mongo (`pais='Uruguay'`) y
  recarga con el código real. Hubo que **borrar+recargar (no UPSERT)** porque la
  `clave_natural` de UY se calcula sobre las columnas crudas y cambia al corregir el encoding.
  `condicion_climatica` está vacía en local → no había `id_clima` que preservar.

**Resultado verificado:** 0 mojibake en PostgreSQL, MongoDB y las 8 matviews. Los tipos
ahora muestran acentos correctos (`COLISIÓN ENTRE VEHÍCULOS`, `CAÍDA`, `ATROPELLO DE PEATÓN`).
UY pasó de 224.350 → **224.347** (la dedup por clave_natural colapsó 3 crudas duplicadas).

> 🐍 **Correr el ETL en el host con `PYTHONIOENCODING=utf-8`** — la consola Windows cp1252
> no imprime los emojis de los `print()` del ETL y lanza `UnicodeEncodeError` sin eso.

---

## 3. Fixes de dashboard (commit `434ccca`)

**3.1 Q9 — el slider de "Radio máximo" no funcionaba** (tab P7 de la página MongoDB).
Los anillos estaban FIJOS en `0-5/5-10/10-20/20+` km → subir el radio solo agrandaba el
bucket "20+" y el `$sort:{_id:1}` ordenaba los rótulos alfabéticamente (10-20 antes que 5-10).
Ahora son **anillos dinámicos** con `$bucket` = 5 bandas iguales de `radio_km/5` (km enteros
porque el slider va de a 5), en orden numérico. Verificado: radio 20 → bandas de 4 km;
radio 50 → bandas de 10 km.

**3.2 Doble borde azul en las tarjetas KPI** (era un bug pre-existente). El selector CSS
`stVerticalBlockBorderWrapper:has(stMetric)` también matcheaba el wrapper **grande** que
Streamlit pone alrededor de TODO el contenido (contiene métricas) → le pintaba el acento
azul además de a cada tarjeta. Fix en `dashboard/ui.py`:
`:not(:has(div[data-testid="stVerticalBlockBorderWrapper"]))` limita la regla a los wrappers
HOJA, y el acento pasa a `box-shadow: inset` (sin el artefacto de esquina del `border-left`).

**3.3 Mapa de calor de España por provincia (NUEVO).** En la página **Geográfica**, al
elegir España (que no tiene coordenadas a nivel de evento) se muestra un **choropleth**:
cada provincia pintada según su volumen de siniestros (escala `Reds`: más siniestros = más
rojo). Detalles:
- GeoJSON empaquetado en **`dashboard/assets/es_provincias.geojson`** (1,3 MB, codeforgermany).
- Match por **`properties.cod_prov`** (código INE), NO por nombre (el GeoJSON usa nombres
  bilingües "A Coruña"/"Illes Balears"/"València"). Mapeo nombre→código en
  `constants.REGION_A_COD_INE`.
- Datos de `mv_acc_region_pais` (todos los años; España solo llega a 2024).
- UY/BR siguen con el mapa de puntos pydeck de siempre.

**3.4 Menores:** mensaje del empty-state de Q9 para **Madrid** (explica que España no tiene
coords a nivel de evento, no es el índice 2dsphere) y nota de Q7 UY (ya no menciona
artefactos latin-1, porque se corrigieron).

> 🛠️ El código del dashboard se **hornea en la imagen** (`COPY . .`), así que cada cambio
> requiere `docker compose build dashboard` + `up -d --force-recreate dashboard` (también
> limpia el caché `st.cache_data`, TTL 1 h). Ya hecho esta sesión.

---

## 4. Estado del stack y los datos (LOCAL, verificado en vivo)

| Servicio | Estado | Dato |
|---|---|---|
| `siniestros_postgres` (primary) | running/healthy | **9.266.565** accidentes (BR 8.371.800 · ES 670.418 · UY **224.347**) |
| `siniestros_postgres_standby` | running/healthy | WAL streaming, read-only |
| `siniestros_mongodb` (PRIMARY) + 2/3 | running | **8.779.385** docs · 2dsphere activo |
| `siniestros_dashboard` | running | http://localhost:8501 health `ok` |

- **Q9 geoespacial** (verificado): Montevideo 69.792 / São Paulo 162.530 siniestros en 20 km;
  Madrid 0 (España sin coords a nivel de evento, esperado).
- **Mojibake**: 0 en PG/Mongo/matviews tras la recarga.
- **Código fuente**: todo UTF-8 limpio. Solo 10 archivos de `evidencia/`/`docs/` están en
  UTF16-LE/BOM (logs de redirección de PowerShell, no afectan el dashboard) — opcional normalizar.

---

## 5. Hallazgos / gotchas para la próxima sesión

- **Página MongoDB lenta en el 1er render**: corre P1–P6 sobre ~8,8 M docs y `st.tabs`
  computa todos los tabs. Tras el primer render quedan cacheadas (TTL 1 h). Para automatizar
  (Playwright): esperar a que P1 renderice ANTES de clickear el tab P7.
- **CDC por hash para DGT** (Brecha 7 de CLAUDE.md): sigue pendiente.
- **Despliegue al servidor del profe (:18504)**: sigue pendiente (esta sesión fue 100% LOCAL).
- El GeoJSON de provincias se commiteó con conversión CRLF (warning de git); JSON lo parsea
  igual, sin impacto.

---

## 6. Cómo verificar / reproducir

```powershell
cd "C:\Users\Lucas\Desktop\Proyecto Ingenieria de Datos"
docker compose up -d postgres mongodb mongodb2 mongodb3 ; docker compose up -d mongo-setup
docker compose up -d postgres_standby dashboard
# Dashboard: http://localhost:8501
#   Q9 dinámico    -> pestaña "MongoDB" > tab "P7 · Geoespacial (Q9)" > mover el slider
#   Choropleth ES  -> pestaña "Geográfica" > País = España
#   KPI sin doble borde -> pestaña "Resumen" (tarjetas de arriba)
```
Recarga de UY (idempotente, ~10 min): `PYTHONIOENCODING=utf-8 python scripts\recarga_uy.py`.
Reconstruir dashboard tras cambios de código: `docker compose build dashboard ; docker compose up -d --force-recreate dashboard`.
NUNCA `docker compose down -v` (borra los volúmenes con los 9,2 M).

---
*Generado por Claude Code (sesión 2026-06-24).*
