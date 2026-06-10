# §4.2.4 — Tablas de Testing: Calidad, CDC e Idempotencia

**Proyecto LIDIA — Ecosistema de Datos Siniestros Viales**  
**UTEC ITR Norte 2026**  
**Corrida:** 2026-06-09 22:18 UTC−3  
**Dataset:** 9.266.912 registros (UY 224.694 · BR 8.371.800 · ES 670.418)  
**Suite:** `tests/test_calidad.py` + `tests/test_cdc.py` + `tests/test_idempotencia.py`  
**Resultado:** **51 passed · 1 skipped · 0 failed** (4 min 53 s)

---

## 1. Completitud — §4.2.4.1

| Columna | Tabla / Motor | NULLs | Total | % NULL | Umbral | Resultado |
|---|---|---:|---:|---:|---|---|
| `fecha` | `proyecto.accidentes` (PG) | 0 | 9.266.912 | 0,00 % | < 50 % | ✅ PASS |
| `gravedad` | `proyecto.accidentes` (PG) | 0 | 9.266.912 | 0,00 % | < 50 % | ✅ PASS |
| `tipo_accidente` | `proyecto.accidentes` (PG) | 0 | 9.266.912 | 0,00 % | < 50 % | ✅ PASS |
| `pais` | `proyecto.ubicacion` (PG) | 0 | 9.266.912 | 0,00 % | < 50 % | ✅ PASS |
| `region` | `proyecto.ubicacion` (PG) | 0 | 9.266.912 | 0,00 % | < 50 % | ✅ PASS |
| `tipo_vehiculo` | `proyecto.vehiculo` (PG) | 0 | 9.266.912 | 0,00 % | < 50 % | ✅ PASS |
| `pais` | `accidentes` (MongoDB) | 0 | 9.266.912 | 0,00 % | < 1 % | ✅ PASS |
| `fecha` | `accidentes` (MongoDB) | 0 | 9.266.912 | 0,00 % | < 1 % | ✅ PASS |
| `gravedad` | `accidentes` (MongoDB) | 0 | 9.266.912 | 0,00 % | < 1 % | ✅ PASS |

> **Nota coordenadas:** La columna `latitud`/`longitud` en `accidentes` no se incluye en el test de completitud porque su ausencia es una limitación documentada por fuente: UY = 100 % con coords; BR = 33,8 % con coords; ES = 0 % (derivación por centroide de provincia, sin lat/lon en el CSV fuente).

---

## 2. Unicidad — §4.2.4.2

| Entidad | Motor | Total filas | IDs únicos | Duplicados | Resultado |
|---|---|---:|---:|---:|---|
| `proyecto.accidentes` | PostgreSQL | 9.266.912 | 9.266.912 | 0 | ✅ PASS |
| `proyecto.ubicacion` | PostgreSQL | 9.266.912 | 9.266.912 | 0 | ✅ PASS |
| `accidentes` por `id_accidente` | MongoDB | — | — | — | ⏭️ SKIP* |

> *SKIP justificado: `id_accidente` (PK de PostgreSQL) no se propaga al loader MongoDB — MongoDB usa su propio `_id` como clave primaria. La unicidad de `_id` es garantizada por el motor. El test de unicidad por clave natural (upsert key: `pais + fecha + lat + lon + fuente`) está cubierto en §4.2.5 (Idempotencia).

---

## 3. Consistencia temporal — §4.2.4.3

| Condición | Motor | Filas fuera de rango | Umbral | Resultado |
|---|---|---:|---|---|
| `fecha` ∈ [2018-01-01, 2025-12-31] | PostgreSQL | 0 | = 0 | ✅ PASS |
| Rango por país: UY ≥ 2018, ≤ 2025 | PostgreSQL | — | Año mín ≥ 2018 | ✅ PASS |
| Rango por país: BR ≥ 2018, ≤ 2025 | PostgreSQL | — | Año mín ≥ 2018 | ✅ PASS |
| Rango por país: ES ≥ 2018, ≤ 2024 | PostgreSQL | — | Año máx ≤ 2024 | ✅ PASS |
| España: `fecha_max` ≤ 2024-12-31 | PostgreSQL | — | Año máx ≤ 2024 | ✅ PASS |
| `fecha` ∈ [2018-01-01, 2025-12-31] | MongoDB | 0 | < 0,1 % | ✅ PASS |

---

## 4. Validez de dominios — §4.2.4.4

| Campo | Motor | Vocabulario esperado | Valores fuera de dominio | Resultado |
|---|---|---|---:|---|
| `gravedad` | PostgreSQL | `{fatal, grave, leve, solo_danos}` | 0 | ✅ PASS |
| `gravedad` | MongoDB | `{fatal, grave, leve, solo_danos}` | 0 | ✅ PASS |
| `gravedad` en raíz del doc | MongoDB | ≥ 99 % docs con campo en raíz | 0 | ✅ PASS |
| `pais` | PostgreSQL | `{Uruguay, Brasil, España}` | 0 | ✅ PASS |
| `pais` | MongoDB | `{Uruguay, Brasil, España}` | 0 | ✅ PASS |
| Coords GeoJSON `type='Point'`* | MongoDB | Solo documentos con coords ≠ null | 0 | ✅ PASS |

> *De 9.266.912 documentos: 3.055.673 tienen coordenadas no nulas (UY 224.694 + BR 2.830.979), todas con `type='Point'`. Los 6.211.239 restantes tienen `coordenadas: null` (ES 670.418 sin coords directas + ~66,2 % de BR), que es una limitación documentada de las fuentes.

---

## 5. Integridad referencial — §4.2.4.5

| FK de `accidentes` | Dimensión | Huérfanos | Resultado |
|---|---|---:|---|
| `id_ubicacion` | `proyecto.ubicacion` | 0 | ✅ PASS |
| `id_vehiculo` | `proyecto.vehiculo` | 0 | ✅ PASS |
| `id_fuente` | `proyecto.fuente_dato` | 0 | ✅ PASS |
| Fuentes semilla (UNASEV, RENAEST, DGT) | `proyecto.fuente_dato` | — | ✅ PASS |

---

## 6. Cobertura de volumen — §4.2.4.6

| País | Mínimo esperado | Registros reales (PG) | Registros reales (MongoDB) | Resultado |
|---|---:|---:|---:|---|
| Uruguay | 150.000 | **224.694** | 224.694 | ✅ PASS |
| Brasil | 7.000.000 | **8.371.800** | 8.371.800 | ✅ PASS |
| España | 500.000 | **670.418** | 670.418 | ✅ PASS |
| **Total** | **8.000.000** | **9.266.912** | **9.266.912** | ✅ PASS |

---

## 7. CDC — §4.2.4.7

### 7.1 Estado del control de cargas

| Fuente | `tabla_destino` | `modo_carga` | `estado` | Registros nuevos | Fecha de carga |
|---|---|---|---|---:|---|
| UNASEV (Uruguay) | `accidentes_uy` | `full` | `ok` | 224.694 | 2026-06-09 02:30 |
| RENAEST (Brasil) | `accidentes_br` | `full` | `ok` | 8.371.800 | 2026-06-09 04:15 |
| DGT (España) | `accidentes_es` | `full` | `ok` | 670.418 | 2026-06-09 06:50 |

> **Tests de control:** `cdc_control` ≥ 3 entradas (✅) · ≥ 1 carga full/ok (✅) · 0 errores en las 3 últimas ejecuciones (✅) · `rechazados` = 0 registros → 0,00 % del total (✅)

### 7.2 Escenario §4.2.4 — Altas y modificación (con ROLLBACK)

| Paso | Operación | Registros | Resultado |
|---|---|---:|---|
| Baseline | `COUNT(tipo_accidente = marker)` antes del test | 0 | ✅ |
| Alta × 5 | `INSERT` 5 registros sintéticos (fecha=2025-12-25) | 5 | ✅ |
| Detección | `SELECT COUNT(marker)` simula filtro CDC | 5 detectados | ✅ |
| Verificación | Registros no persisten tras ROLLBACK | 0 | ✅ |
| Modificación | `UPDATE gravedad leve → fatal` en 1 registro | 1 | ✅ |
| Verificación | Nuevo valor correcto + diferente al original | ✅ | ✅ |
| Verificación | Modificación no persiste tras ROLLBACK | 0 | ✅ |
| Escenario completo | Alta × 5 + modificación × 1 + ROLLBACK | — | ✅ |
| Post-CDC | Total producción intacto (9.266.912) | 9.266.912 | ✅ |

---

## 8. Idempotencia — §4.2.5

| Paso | Operación | Resultado esperado | Resultado real | Test |
|---|---|---|---|---|
| Baseline | `COUNT(marker)` = 0 antes del test | 0 | 0 | ✅ PASS |
| 1ª carga | `INSERT` 6 registros sintéticos | 6 | 6 | ✅ PASS |
| DELETE | `DELETE WHERE marker` | 6 eliminados | 6 | ✅ PASS |
| 2ª carga | `INSERT` mismos 6 registros | 6 (no 12) | 6 | ✅ PASS |
| ROLLBACK + producción | `COUNT(accidentes)` = 9.266.912 | 9.266.912 | 9.266.912 | ✅ PASS |
| MongoDB upsert × 2 | `replace_one(upsert=True)` dos veces | 1 doc (no 2) | 1 | ✅ PASS |

**Conclusión:** La estrategia DELETE + INSERT (PostgreSQL) y `replace_one(upsert=True)` (MongoDB) son idempotentes: N ejecuciones sobre el mismo input producen el mismo estado final.

---

## 9. Valores para §4.3 — Fatales y cobertura geoespacial

### 9.1 Distribución de gravedad por país (producción 2026-06-09)

| País | fatal | grave | leve | solo_danos | Total |
|---|---:|---:|---:|---:|---:|
| Uruguay | 3.248 | 23.567 | 134.706 | 63.173 | **224.694** |
| Brasil | 176.534 | — ¹ | 7.140.618 | 1.054.648 | **8.371.800** |
| España | 9.392 | 53.396 | 607.630 | — ² | **670.418** |
| **Total** | **189.174** | **76.963** | **7.882.954** | **1.117.821** | **9.266.912** |
| % del total | 2,04 % | 0,83 % | 85,06 % | 12,06 % | 100 % |

> ¹ RENAEST no distingue heridos graves de leves → `grave = NULL` para todos los registros de Brasil (limitación documentada).  
> ² DGT España no tiene categoría "solo daños materiales" como valor separado → todos los accidentes sin víctimas quedan en `leve` (peor resultado declarado).

### 9.2 Cobertura geoespacial (% con latitud y longitud no nulas)

| País | Con coordenadas | Total | % cobertura |
|---|---:|---:|---:|
| Uruguay | 224.694 | 224.694 | **100,0 %** |
| Brasil | 2.829.979 | 8.371.800 | **33,8 %** |
| España | 0 | 670.418 | **0,0 %** |
| **Total** | **3.054.673** | **9.266.912** | **33,0 %** |

> España: los microdatos DGT no incluyen coordenadas lat/lon — solo `COD_PROVINCIA` y `COD_MUNICIPIO`. La geocodificación por centroide de provincia (52 centroides) se realiza en el paso post-carga (`geocodificar_espana.py`) y actualiza MongoDB, pero no PostgreSQL. Limitación documentada.  
> Brasil: ~66 % de registros RENAEST no tienen coordenadas en el dataset fuente (campo vacío). Limitación documentada.

---

*Generado por Claude Code sobre estado de producción 2026-06-09. Reemplaza tablas del Anexo D (corrida vieja con España 898.493 y tabla `persona.id_persona`).*
