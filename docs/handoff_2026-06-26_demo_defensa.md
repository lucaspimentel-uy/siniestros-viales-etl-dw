# Handoff — 2026-06-26 · Kit de demo defensa + corrección CSV + limpieza rechazados

**Proyecto LIDIA · Ecosistema de Datos Siniestros Viales UY/BR/ES · UTEC ITR Norte 2026**
**Branch:** `feature/m7-dashboard` · **Leer primero:** este archivo
**Reemplaza** como "leer primero" al `handoff_2026-06-25_geo_heatmaps.md` (que sigue válido para todo lo de mapas).

> Objetivo de la sesión: preparar el kit de documentos para la defensa en vivo.
> Tres guías nuevas + corrección del dataset de demo + limpieza de registros huérfanos en rechazados.

---

## 1. Documentos nuevos en `docs/demo_defensa/`

| Archivo | Qué es |
|---|---|
| `DEMO_3MIN_LOCAL.txt` | Guión compacto para la demo en 3 minutos (stack → ETL → dashboard) |
| `DEMO_USUARIOS_PERMISOS.txt` | Demo específica de usuarios y permisos (PG + Mongo): qué puede y qué no puede cada usuario |

**Estructura de la demo de permisos:**
- PG `dashboard_user` → rol `lector`: SELECT ✅ · INSERT/DELETE/CREATE ❌
- PG `etl_user` → rol `etl_writer`: SELECT/INSERT/UPDATE/DELETE ✅ · CREATE/DROP ❌
- PG `replicator` → atributo REPLICATION: WAL ✅ · schema ❌
- Mongo `dashboard_mongo` → `read`: find ✅ · insert/delete ❌
- Mongo `etl_mongo` → `readWrite`: insert/delete ✅ · createCollection ❌

---

## 2. Corrección del dataset `demo_uy_nuevos.csv`

**Problema:** el dataset había sido editado manualmente cambiando el separador de fechas
de `/` a `-` y el año de 4 a 2 dígitos (ej. `12/15/2025` → `12-14-25`). La función
`parsear_fecha_mixta` solo acepta `%m/%d/%Y`, `%d/%m/%Y` y `%Y-%m-%d` — los guiones con
año corto no matchean ninguno. Resultado: las 6 filas se rechazaban por "Fecha inválida".
Adicionalmente, 2 filas vacías (`,,,,,,,,,,`) sumaban 2 rechazos extra.

**Fix:** reescribir el CSV con fechas en formato correcto y sin filas vacías.

**Estado actual del CSV** (`docs/demo_defensa/datasets/demo_uy_nuevos.csv`):

| Fila | Fecha | X / Y | Resultado | Motivo |
|---|---|---|---|---|
| 1 | `12/15/2025` | 575370 / 6137570 | ✅ válida | Montevideo, FATAL |
| 2 | `12/16/2025` | 581630 / 6141550 | ✅ válida | Las Piedras, LEVE |
| 3 | `12/17/2025` | 575000 / 6137000 | ✅ válida | Montevideo, GRAVE |
| 4 | `99/99/9999` | coords OK | ❌ rechazada | Fecha inválida |
| 5 | `14-12-2025` | coords OK | ❌ rechazada | Formato incorrecto (guiones) |
| 6 | `12/18/2025` | vacías | ❌ rechazada | Coordenadas inválidas |

**Salida esperada del demo_pipeline.py:**
```
1ª corrida → 3 válidos cargados · 3 rechazados · Total 9.266.565 → 9.266.568
2ª corrida → 0 nuevos / 3 modificados (idempotente) · Total no cambia
--limpiar  → 0 en accidentes demo · 0 en rechazados · tabla limpia
```

---

## 3. Limpieza de registros huérfanos en `rechazados`

Las 2 filas vacías del CSV roto habían generado 2 registros en `proyecto.rechazados`
con `tipo_accidente: nan` — sin el marcador `(DEMO DEFENSA)`, por lo que el
`--limpiar` no los eliminaba (el filtro es `LIKE '%(DEMO DEFENSA)%'`).

Se boraron directamente por ID (33 y 34). La tabla `rechazados` queda en 0 registros.

> **Gotcha para el futuro:** si se edita el CSV y se dejan filas completamente vacías,
> `demo_pipeline.py` las rechaza (fecha inválida) y quedan huérfanas en rechazados
> porque no contienen el marcador. Solución: no dejar filas vacías en el CSV de demo.

---

## 4. Estado del stack (LOCAL, verificado)

| Servicio | Estado | Dato |
|---|---|---|
| `siniestros_postgres` (primary) | running/healthy | 9.266.565 accidentes |
| `siniestros_postgres_standby` | running/healthy | WAL streaming |
| `siniestros_mongodb` (PRIMARY) + 2/3 | running | 9.266.565 docs · 2dsphere activo |
| `siniestros_dashboard` | running | http://localhost:8501 |
| `proyecto.rechazados` | 0 registros | limpio para la demo |

---

## 5. Checklist antes de la defensa

```
[ ] docker compose ps  → todos healthy
[ ] http://localhost:8501  → dashboard responde
[ ] Abrir "Geográfica" y "MongoDB" 1 min antes  → caché caliente
[ ] python scripts\demo_pipeline.py --limpiar  → confirmar 0 en rechazados
[ ] Ensayo completo: python scripts\demo_pipeline.py (x2) + --limpiar
[ ] PowerShell con PASO 0 cargado (credenciales)
[ ] No correr docker compose down -v  → borra los 9.2 M
```

---

## 6. Guiones disponibles (usar según tiempo disponible)

| Archivo | Duración | Cuándo usar |
|---|---|---|
| `DEMO_3MIN_LOCAL.txt` | ~3 min | Demo principal: stack + ETL + dashboard |
| `DEMO_USUARIOS_PERMISOS.txt` | ~3 min | Si preguntan por seguridad / roles |
| `GUION_DEMO_EN_VIVO_5-7min.txt` | ~5–7 min | Versión extendida con EXPLAIN y failover |
| `DEMO_VIVO_COMANDOS.txt` | referencia | Solo comandos, sin texto de apoyo |

---

*Generado por Claude Code (sesión 2026-06-26). La defensa es hoy.*
