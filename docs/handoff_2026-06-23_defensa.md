# Handoff — 2026-06-23 · Preparación de la DEFENSA en vivo

**Proyecto LIDIA · Ecosistema de Datos Siniestros Viales UY/BR/ES · UTEC ITR Norte 2026**
**Branch:** `feature/m7-dashboard` · **Leer primero:** este archivo + memoria `project_defensa_demo.md`

> Objetivo de la sesión: verificar que todo está OK para la demostración en vivo de la
> defensa y dejar guías de prueba listas. Resultado: stack levantado y verificado end-to-end,
> kit de demo creado y commiteado, `cdc.py` arreglado, dashboard reconstruido.

---

## 1. Estado del stack (LOCAL, verificado en vivo 2026-06-23)

Todo levantado con `docker compose` y comprobado:

| Servicio | Estado | Dato verificado |
|---|---|---|
| `siniestros_postgres` (primary) | running/healthy | **9.266.565** accidentes (BR 8.371.800 · ES 670.418 · UY 224.347) |
| `siniestros_postgres_standby` | running/healthy | WAL streaming `async`, en recovery, mismos 9.266.565 (read-only) |
| `siniestros_mongodb` (PRIMARY) | running | **8.779.385** docs · índice **2dsphere activo** |
| `siniestros_mongodb2` (SECONDARY) / `mongodb3` (ARBITER) | running | quórum OK |
| `siniestros_dashboard` | running | http://localhost:8501 health `ok` |

Otros chequeos en vivo:
- **WHO/alcohol**: estaba en 0 → **cargado** (69 filas UY/BR/ES 2000–2022) con `python etl/cargar_indicador_who.py`.
- **CDC** (`pytest tests/test_cdc.py`): `7 passed, 4 skipped` (los skips = `cdc_control` vacía en local).
- **Optimización §4.2.6**: Q10 sargable → `Index Only Scan idx_accidentes_fecha_covid`, `Heap Fetches: 0` (~4,3 s) vs EXTRACT no sargable (~12,7 s, `Rows Removed by Filter: 3.244.592`).
- **Q9 geoespacial**: `$geoWithin` 5km Montevideo = 29.299; `$geoNear` 2km = 9.374 (usa el 2dsphere).

> Diferencias LOCAL vs SERVIDOR (no son errores, documentar como honestidad metodológica):
> UY local 224.347 (server 224.694, total 9.266.912, −347 por ETL cortado); Mongo 8,78M < PG 9,27M (cobertura de carga local).

---

## 2. Lo que se hizo esta sesión (commits en `feature/m7-dashboard`)

- `40c84f7` **fix(cdc)**: `etl/cdc/cdc.py` alineado al esquema desplegado de `cdc_control`. Ver §4.
- `98def82` **docs(defensa)**: kit de demo (13 guías + dataset + mini-ETL). Ver §3.
- Dashboard **reconstruido** (`docker compose build dashboard` + `--force-recreate`): la imagen ahora incluye los cambios de `dashboard/app.py` y `dashboard/ui.py`.

---

## 3. Kit de demostración (en el repo)

**`docs/demo_defensa/`** — 13 guías `.txt` para abrir como pestañas en Notepad++ (una por prueba:
00 índice/checklist · 01 setup · 02 verificación · 03 CDC · 04 nuevo dato crudo+ETL · 05 rechazo ·
06 idempotencia · 07 calidad DAMA · 08 Q1–Q10 SQL+Mongo · 09 optimización · 10 replicación/failover ·
11 dashboard · 12 plan B). Cada una: objetivo, qué decir al tribunal, pasos copy/paste, resultado esperado, limpieza.

  Abrir todas: `& "C:\Program Files\Notepad++\notepad++.exe" (Get-ChildItem "docs\demo_defensa\*.txt")`

**`scripts/demo_pipeline.py`** — mini-ETL que corre el código REAL (`transformar_uruguay` + `cargar_pais` UPSERT)
sobre `docs/demo_defensa/datasets/demo_uy_nuevos.csv` (5 filas: 3 válidas + 2 rechazadas), en segundos en
vez de los ~75 min del full. Idempotente. `--limpiar` borra solo lo marcado `(DEMO DEFENSA)`.
Verificado: corrida 1 → +3 nuevos; corrida 2 → 0 nuevos / 3 modificados; rechazos en `proyecto.rechazados`.

> ⚠️ **Las guías asumen PowerShell, no cmd.exe.** En cmd, `Get-Content` → `type`, e `Invoke-WebRequest`/
> here-strings `@'...'@` no existen. (Ya aclarado en las guías 00 y 01.)

---

## 4. El fix de CDC (qué era el desajuste)

`proyecto.cdc_control` está definida en `sql/init.sql` con columnas
`id_cdc / tabla_destino / ultima_carga / registros_nuevos / registros_modificados / modo_carga / estado`
(es lo que esperan `tests/test_cdc.py` y el informe §4.2.4). El **viejo** `cdc.py` usaba otras columnas
(`pais / ultima_fecha / registros_procesados`) → `python etl/cdc/cdc.py` fallaba (`column "pais" does not exist`,
`tabla_destino NOT NULL`, y `permission denied` en el CREATE porque `etl_user` no tiene DDL).

**Arreglado (`40c84f7`):**
- `crear_tabla_control`: mismo DDL que init.sql + tolerante a falta de DDL (rollback + `to_regclass`).
- `get_ultima_fecha`: **high-water-mark DERIVADO de los datos** (`MAX(a.fecha)` por país vía JOIN ubicacion),
  no de una columna de `cdc_control`. La tabla solo **loguea** la corrida.
- `actualizar_control` / `carga_incremental_sql`: firmas nuevas, registran cada corrida incremental.

**Matices documentar en defensa:**
- CDC diferenciado por fuente (CLAUDE.md §3.6 / Brecha 7): DGT por hash MD5 sigue PENDIENTE (hoy todas por fecha).
- Los scripts de carga NO siembran `cdc_control` → en local está vacía (4 tests de control skipean; en server pasan).
- Para la DEMO usar `pytest tests/test_cdc.py` o el SQL manual de la guía 03 (el `__main__` de cdc.py hace extract completo, pesado).

---

## 5. Hallazgos / brechas abiertas

- **MongoDB sin validador**: la colección viva `accidentes` NO tiene el `$jsonSchema` de `mongo/init_mongo.js`
  (se perdió al recrearla en la carga) → un `gravedad` fuera de enum entra. El control de dominio efectivo hoy
  es **PostgreSQL CHECK** (`accidentes_gravedad_check`, `accidentes_fecha_check`) + capa TRANSFORM del ETL.
  Opción de reaplicar con `collMod` (validationLevel `moderate`) en la guía 12 — riesgoso si `strict`.
- **CDC por hash para DGT** (Brecha 7): no implementado.
- **Despliegue al servidor del profe (:18504)**: sigue pendiente/bloqueado por deps (ver `project_dashboard_m7` y
  `docs/handoff_2026-06-16_deploy_server.md`). Esta sesión fue 100% LOCAL.

---

## 6. Working tree SIN commitear (decidir en el nuevo chat)

```
 M dashboard/app.py        <- cambios previos; YA están dentro de la imagen reconstruida
 M dashboard/ui.py         <- idem
 M docs/demo_defensa/00_INDICE_Y_CHECKLIST.txt   <- nota "usar PowerShell" agregada
 M docs/demo_defensa/01_SETUP_LEVANTAR_STACK.txt <- idem
```
Pendientes de decisión:
- ¿Commitear los cambios de `dashboard/app.py` + `ui.py`? (su contenido ya corre en el contenedor).
- ¿Commitear las ediciones de las guías 00/01? (mejora menor: aclaración PowerShell).
- La branch `feature/m7-dashboard` **NO se pusheó** esta sesión (último push previo: `700cd31`). Avisar si se quiere `git push`.

---

## 7. Arrancar para ensayar (resumen)

```powershell
cd "C:\Users\Lucas\Desktop\Proyecto Ingenieria de Datos"
docker compose up -d postgres mongodb mongodb2 mongodb3 ; docker compose up -d mongo-setup
docker compose up -d postgres_standby dashboard
# requisito: mongod NATIVO del host APAGADO (libera 27017) — ver guía 12
```
Verificación rápida y guion de demo: guías `02` y `00`. Limpieza tras ensayar: `python scripts\demo_pipeline.py --limpiar`.
NUNCA `docker compose down -v` (borra los volúmenes con los 9,2 M).

---
*Generado por Claude Code (sesión defensa). Reemplaza como "leer primero" al handoff de deploy server para el contexto de la defensa.*
