-- Q: Porcentaje de siniestros fatales vs. consumo de alcohol per cápita
-- por país y año (2018–2022, intersección con cobertura WHO).
-- JOIN semántico sobre (pais, anio) — no hay FK directa.
-- CAVEAT: correlación ecológica país-año. Ver docs/indicador_who.md.

SET max_parallel_workers_per_gather = 0;

SELECT
    u.pais,
    EXTRACT(YEAR FROM a.fecha)::INT                                            AS anio,
    COUNT(*)                                                                   AS total_siniestros,
    COUNT(*) FILTER (WHERE a.gravedad = 'fatal')                               AS siniestros_fatales,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE a.gravedad = 'fatal')
             / NULLIF(COUNT(*), 0),
        2
    )                                                                          AS pct_fatal,
    iw.valor                                                                   AS litros_alcohol_per_capita
FROM proyecto.accidentes a
JOIN proyecto.ubicacion u
    ON a.id_ubicacion = u.id_ubicacion
LEFT JOIN proyecto.indicador_who iw
    ON  iw.pais          = u.pais
    AND iw.anio          = EXTRACT(YEAR FROM a.fecha)::INT
    AND iw.indicador_cod = 'SA_0000001688'
    AND iw.sexo          = 'TOTAL'
WHERE u.pais IN ('Uruguay', 'Brasil', 'España')
  AND EXTRACT(YEAR FROM a.fecha) BETWEEN 2018 AND 2022
GROUP BY
    u.pais,
    EXTRACT(YEAR FROM a.fecha)::INT,
    iw.valor
ORDER BY u.pais, anio;
