-- Q10 — Impacto de COVID-19 en el volumen de siniestros (índice 2020–2024 vs
-- baseline 2018–2019), por país. Versión OPTIMIZADA (§4.2.6, EF).
--
-- OPTIMIZACIÓN (formulación sargable + índice parcial covering):
--   · La versión original filtraba con EXTRACT(YEAR FROM a.fecha) IN (...) /
--     BETWEEN, predicado NO sargable ⇒ el planner no podía usar un índice de
--     fecha como condición de acceso (Filter sobre todo + sort externo a disco).
--   · Aquí se usan RANGOS de fecha equivalentes (fecha >= X AND fecha < Y), que
--     SÍ son sargables, y el índice parcial covering idx_accidentes_fecha_covid
--     (fecha, id_ubicacion) WHERE fecha ∈ [2018-01-01, 2025-01-01) ⇒ Index Only
--     Scan (Heap Fetches 0) + HashAggregate (sin sort a disco).
--   · Resultado IDÉNTICO a la versión original (15 filas verificadas).
--
-- Equivalencias de filtro (fecha es DATE):
--   EXTRACT(YEAR FROM fecha) IN (2018,2019)     ≡ fecha ∈ [2018-01-01, 2020-01-01)
--   EXTRACT(YEAR FROM fecha) BETWEEN 2020 AND 2024 ≡ fecha ∈ [2020-01-01, 2025-01-01)
--
-- Evidencia antes/después (serial, mediana de 4 corridas): 19.611 ms → 5.227 ms
-- (3,75×; 6,2× vs baseline §4.2.6 de 32.510 ms). Ver docs/optimizacion_rendimiento_4_2_6.md.

SET max_parallel_workers_per_gather = 0;

WITH base AS (   -- promedio anual del baseline pre-pandemia (2018–2019)
    SELECT u.pais, COUNT(*)::numeric / 2 AS promedio_base
    FROM proyecto.accidentes a
    JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
    WHERE a.fecha >= DATE '2018-01-01' AND a.fecha < DATE '2020-01-01'
    GROUP BY u.pais
),
anual AS (       -- volumen anual del período pandémico / recuperación (2020–2024)
    SELECT u.pais, EXTRACT(YEAR FROM a.fecha)::int AS anio, COUNT(*)::numeric AS total
    FROM proyecto.accidentes a
    JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
    WHERE a.fecha >= DATE '2020-01-01' AND a.fecha < DATE '2025-01-01'
    GROUP BY u.pais, anio
)
SELECT a.pais, a.anio,
       ROUND((a.total / b.promedio_base - 1) * 100, 2) AS indice_pct
FROM anual a JOIN base b ON a.pais = b.pais
ORDER BY a.pais, a.anio;
