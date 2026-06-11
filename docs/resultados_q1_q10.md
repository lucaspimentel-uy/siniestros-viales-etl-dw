# Resultados Q1–Q10 — Estado de producción 2026-06-09

**Registro total:** 9.266.912 (UY 224.694 · BR 8.371.800 · ES 670.418)

Consultas ejecutadas sobre PostgreSQL 15 y MongoDB 6 (Docker local).
Todas las queries provienen de `dashboard/app.py` y `tests/test_rendimiento.py`.

---
## Q1 — Evolución anual del número total de siniestros por país (2018–2025)

**Query (dashboard/app.py:165):**
```sql
SELECT EXTRACT(YEAR FROM a.fecha)::int AS anio, u.pais, COUNT(*) AS total
FROM proyecto.accidentes a JOIN proyecto.ubicacion u ON a.id_ubicacion = u.id_ubicacion
WHERE EXTRACT(YEAR FROM a.fecha) BETWEEN 2018 AND 2025
GROUP BY anio, u.pais ORDER BY anio, u.pais
```

**Tabla de resultados (N = 9,266,912):**

| Año | Brasil | España | Uruguay | Total |
| --- | --- | --- | --- | --- |
| 2018 | 749,134 | 102,299 | 28,852 | 880,285 |
| 2019 | 1,031,973 | 104,080 | 27,608 | 1,163,661 |
| 2020 | 928,810 | 72,959 | 24,031 | 1,025,800 |
| 2021 | 1,042,122 | 89,862 | 26,027 | 1,158,011 |
| 2022 | 1,108,985 | 97,916 | 28,441 | 1,235,342 |
| 2023 | 1,185,420 | 101,306 | 28,754 | 1,315,480 |
| 2024 | 1,155,582 | 101,996 | 29,976 | 1,287,554 |
| 2025 | 1,169,774 | — | 31,005 | 1,200,779 |

> España no reporta 2025. El período comparable estricto es 2018–2024.

---
## Q2 — Variación interanual y distribución de gravedad

### 2a. Variación interanual global (todos los países)

**Query (dashboard/app.py:178):** LAG sobre COUNT(*) anual global.

| Año | Total global | Variación % |
| --- | --- | --- |
| 2018 | 880,285 | — |
| 2019 | 1,163,661 | 32.19 |
| 2020 | 1,025,800 | -11.85 |
| 2021 | 1,158,011 | 12.89 |
| 2022 | 1,235,342 | 6.68 |
| 2023 | 1,315,480 | 6.49 |
| 2024 | 1,287,554 | -2.12 |
| 2025 | 1,200,779 | -6.74 |

> 2020: caída de −11.85 % (efecto COVID). 2021–2023: rebote sostenido.

### 2b. % fatal por año y país

**Query (dashboard/app.py:263):**

| Año | % fatal BR | % fatal ES | % fatal UY |
| --- | --- | --- | --- |
| 2018 | 3.201 | 1.412 | 1.657 |
| 2019 | 2.361 | 1.348 | 1.391 |
| 2020 | 2.335 | 1.510 | 1.506 |
| 2021 | 2.198 | 1.357 | 1.545 |
| 2022 | 1.971 | 1.422 | 1.406 |
| 2023 | 1.726 | 1.413 | 1.335 |
| 2024 | 1.874 | 1.374 | 1.331 |
| 2025 | 1.678 | — | 1.416 |

> BR parte de 3.2 % en 2018 y desciende a 1.7–1.9 % desde 2022 (mejora en registro, no necesariamente en mortalidad real).

### 2c. Distribución absoluta de gravedad por país (acumulado 2018–2025)

**Query (dashboard/app.py:330):** gravedad IS NOT NULL

| País | fatal | grave | leve | solo_danos | NOTA |
| --- | --- | --- | --- | --- | --- |
| Brasil | 176,534 | NULL | 7,140,618 | 1,054,648 | RENAEST no distingue grave/leve |
| España | 9,392 | 53,396 | 607,630 | 0 |  |
| Uruguay | 3,248 | 23,567 | 134,706 | 63,173 |  |

> **Limitación BR:** `grave` es siempre NULL (RENAEST no registra esta categoría).

---
## Q3 — Franja horaria con mayor proporción de fatales

**Query (dashboard/app.py:348):**
```sql
SELECT u.pais, EXTRACT(HOUR FROM a.hora)::int AS hora,
       COUNT(*) AS total,
       ROUND(COUNT(CASE WHEN a.gravedad='fatal' THEN 1 END)*100.0/NULLIF(COUNT(*),0),2) AS pct_fatal
FROM proyecto.accidentes a JOIN proyecto.ubicacion u ON a.id_ubicacion=u.id_ubicacion
WHERE a.hora IS NOT NULL GROUP BY u.pais, hora
```

> **Nota técnica:** La query del dashboard agrupa por `hora` que en PostgreSQL
> resuelve como la columna `a.hora TIME` (no el alias entero), produciendo 1488 filas
> granulares. Los valores abajo son post-procesados (suma de totales + pct_fatal ponderado).

### Brasil (N con hora = 8,162,030)

| Hora | Total | % del total diario | % fatal (pond.) |
| --- | --- | --- | --- |
| 0 | 204,705 | 2.5% | 5.71% |
| 1 | 87,284 | 1.1% | 5.12% |
| 2 | 69,797 | 0.9% | 5.85% |
| 3 | 63,222 | 0.8% | 6.16% |
| 4 | 69,084 | 0.8% | 6.10% |
| 5 | 97,669 | 1.2% | 5.39% |
| 6 | 206,409 | 2.5% | 2.86% |
| 7 | 429,257 | 5.3% | 1.38% |
| 8 | 403,930 | 4.9% | 1.28% |
| 9 | 383,095 | 4.7% | 1.35% |
| 10 | 420,892 | 5.2% | 1.26% |
| 11 | 469,416 | 5.8% | 1.14% |
| 12 | 520,575 | 6.4% | 1.08% |
| 13 | 471,466 | 5.8% | 1.11% |
| 14 | 464,961 | 5.7% | 1.29% |
| 15 | 484,685 | 5.9% | 1.35% |
| 16 | 525,202 | 6.4% | 1.43% |
| 17 | 623,280 | 7.6% | 1.42% |
| 18 | 621,347 | 7.6% | 1.94% |
| 19 | 504,122 | 6.2% | 2.45% |
| 20 | 360,184 | 4.4% | 2.72% |
| 21 | 280,899 | 3.4% | 2.90% |
| 22 | 232,019 | 2.8% | 3.12% |
| 23 | 168,530 | 2.1% | 3.82% |

> Hora pico en volumen: **17h** (623,280 siniestros, 7.6% del total).
> Hora pico en % fatal: **3h** (6.2% fatales).

### Uruguay (N con hora = 224,694)

| Hora | Total | % del total diario | % fatal (pond.) |
| --- | --- | --- | --- |
| 0 | 4,663 | 2.1% | 1.87% |
| 1 | 3,617 | 1.6% | 2.46% |
| 2 | 2,767 | 1.2% | 2.82% |
| 3 | 2,370 | 1.1% | 2.53% |
| 4 | 2,477 | 1.1% | 3.03% |
| 5 | 4,004 | 1.8% | 2.75% |
| 6 | 6,305 | 2.8% | 2.62% |
| 7 | 8,282 | 3.7% | 1.86% |
| 8 | 9,789 | 4.4% | 1.13% |
| 9 | 8,868 | 3.9% | 1.18% |
| 10 | 9,769 | 4.3% | 1.31% |
| 11 | 11,860 | 5.3% | 0.96% |
| 12 | 13,856 | 6.2% | 0.97% |
| 13 | 12,755 | 5.7% | 1.00% |
| 14 | 12,070 | 5.4% | 1.33% |
| 15 | 12,694 | 5.6% | 1.35% |
| 16 | 14,379 | 6.4% | 1.02% |
| 17 | 17,205 | 7.7% | 1.10% |
| 18 | 17,193 | 7.7% | 1.31% |
| 19 | 14,685 | 6.5% | 1.63% |
| 20 | 11,789 | 5.2% | 1.59% |
| 21 | 9,813 | 4.4% | 1.79% |
| 22 | 7,748 | 3.4% | 1.59% |
| 23 | 5,736 | 2.6% | 1.57% |

> Hora pico en volumen: **17h** (17,205 siniestros, 7.7% del total).
> Hora pico en % fatal: **4h** (3.0% fatales).

### España (N con hora = 670,418)

| Hora | Total | % del total diario | % fatal (pond.) |
| --- | --- | --- | --- |
| 0 | 11,037 | 1.6% | 2.64% |
| 1 | 7,373 | 1.1% | 2.64% |
| 2 | 5,141 | 0.8% | 3.29% |
| 3 | 4,452 | 0.7% | 4.34% |
| 4 | 4,543 | 0.7% | 4.09% |
| 5 | 6,895 | 1.0% | 3.15% |
| 6 | 12,425 | 1.9% | 2.71% |
| 7 | 24,241 | 3.6% | 1.63% |
| 8 | 33,267 | 5.0% | 1.09% |
| 9 | 35,145 | 5.2% | 1.15% |
| 10 | 33,539 | 5.0% | 1.34% |
| 11 | 38,993 | 5.8% | 1.27% |
| 12 | 42,930 | 6.4% | 1.16% |
| 13 | 47,207 | 7.0% | 1.07% |
| 14 | 50,716 | 7.6% | 0.96% |
| 15 | 41,431 | 6.2% | 1.02% |
| 16 | 37,316 | 5.6% | 1.24% |
| 17 | 40,147 | 6.0% | 1.29% |
| 18 | 43,505 | 6.5% | 1.37% |
| 19 | 42,717 | 6.4% | 1.30% |
| 20 | 38,084 | 5.7% | 1.28% |
| 21 | 30,391 | 4.5% | 1.54% |
| 22 | 23,783 | 3.5% | 1.61% |
| 23 | 15,140 | 2.3% | 2.07% |

> Hora pico en volumen: **14h** (50,716 siniestros, 7.6% del total).
> Hora pico en % fatal: **3h** (4.3% fatales).

---
## Q4 — Día de semana con mayor incidencia

**Query (dashboard/app.py:372):**
```sql
SELECT u.pais, TO_CHAR(a.fecha,'Dy') AS dia, EXTRACT(DOW FROM a.fecha)::int AS num_dia,
       COUNT(*) AS total,
       ROUND(COUNT(CASE WHEN a.gravedad='fatal' THEN 1 END)*100.0/NULLIF(COUNT(*),0),2) AS pct_fatal
FROM proyecto.accidentes a JOIN proyecto.ubicacion u ON a.id_ubicacion=u.id_ubicacion
GROUP BY u.pais, dia, num_dia ORDER BY u.pais, num_dia
```

### Brasil
| Día | Total | % semana | % fatal |
| --- | --- | --- | --- |
| Sun | 1,002,168 | 12.0% | 3.77% |
| Mon | 1,218,662 | 14.6% | 1.84% |
| Tue | 1,171,866 | 14.0% | 1.59% |
| Wed | 1,187,214 | 14.2% | 1.65% |
| Thu | 1,204,124 | 14.4% | 1.72% |
| Fri | 1,356,840 | 16.2% | 1.79% |
| Sat | 1,230,926 | 14.7% | 2.69% |
> Mayor volumen: **Fri** (1,356,840 · 16.2%).
> Mayor % fatal: **Sun** (3.77%).

### España
| Día | Total | % semana | % fatal |
| --- | --- | --- | --- |
| Sun | 94,688 | 14.1% | 1.43% |
| Mon | 105,912 | 15.8% | 1.32% |
| Tue | 89,170 | 13.3% | 1.41% |
| Wed | 92,038 | 13.7% | 1.43% |
| Thu | 95,225 | 14.2% | 1.42% |
| Fri | 102,471 | 15.3% | 1.42% |
| Sat | 90,914 | 13.6% | 1.39% |
> Mayor volumen: **Mon** (105,912 · 15.8%).
> Mayor % fatal: **Sun** (1.43%).

### Uruguay
| Día | Total | % semana | % fatal |
| --- | --- | --- | --- |
| Sun | 28,711 | 12.8% | 2.09% |
| Mon | 32,391 | 14.4% | 1.24% |
| Tue | 31,301 | 13.9% | 1.27% |
| Wed | 31,761 | 14.1% | 1.32% |
| Thu | 32,083 | 14.3% | 1.20% |
| Fri | 35,435 | 15.8% | 1.36% |
| Sat | 33,012 | 14.7% | 1.72% |
> Mayor volumen: **Fri** (35,435 · 15.8%).
> Mayor % fatal: **Sun** (2.09%).

---
## Q5 — Patrón estacional mensual

**Query (dashboard/app.py:199):**
```sql
SELECT EXTRACT(MONTH FROM a.fecha)::int AS mes, u.pais, COUNT(*) AS total
FROM proyecto.accidentes a JOIN proyecto.ubicacion u ON a.id_ubicacion=u.id_ubicacion
GROUP BY mes, u.pais ORDER BY mes, u.pais
```

| Mes | Brasil | % BR | España | % ES | Uruguay | % UY |
| --- | --- | --- | --- | --- | --- | --- |
| Ene | 649,594 | 7.8% | 52,868 | 7.9% | 17,556 | 7.8% |
| Feb | 658,167 | 7.9% | 51,241 | 7.6% | 16,986 | 7.6% |
| Mar | 696,779 | 8.3% | 52,176 | 7.8% | 18,609 | 8.3% |
| Abr | 663,875 | 7.9% | 49,081 | 7.3% | 17,420 | 7.8% |
| May | 696,324 | 8.3% | 56,910 | 8.5% | 18,830 | 8.4% |
| Jun | 688,064 | 8.2% | 60,188 | 9.0% | 18,774 | 8.4% |
| Jul | 695,096 | 8.3% | 63,206 | 9.4% | 18,911 | 8.4% |
| Ago | 725,802 | 8.7% | 54,596 | 8.1% | 18,893 | 8.4% |
| Sep | 710,285 | 8.5% | 57,459 | 8.6% | 18,283 | 8.1% |
| Oct | 742,023 | 8.9% | 61,781 | 9.2% | 19,583 | 8.7% |
| Nov | 701,774 | 8.4% | 56,491 | 8.4% | 19,585 | 8.7% |
| Dic | 744,017 | 8.9% | 54,421 | 8.1% | 21,264 | 9.5% |

> BR: pico en **Dic**. ES: pico en **Jul**, mínimo en **Abr** (COVID-afectado). UY: pico en **Dic**.

---
## Q6 — Top 10 regiones con más siniestros por país

**Query (dashboard/app.py:418):** WHERE u.pais = <pais> AND u.region IS NOT NULL, LIMIT 20 (top 10 relevantes mostrados)

### Uruguay (N con región = 180,324 de las top-10)
| # | Región | Total | Fatales | % fatal |
| --- | --- | --- | --- | --- |
| 1 |  MONTEVIDEO | 62,427 | 772 | 1.24% |
| 2 |  CANELONES | 28,972 | 628 | 2.17% |
| 3 |  MALDONADO | 21,127 | 251 | 1.19% |
| 4 |  COLONIA | 12,603 | 190 | 1.51% |
| 5 |  PAYSANDU | 12,085 | 126 | 1.04% |
| 6 |  SALTO | 10,849 | 116 | 1.07% |
| 7 |  SORIANO | 8,712 | 80 | 0.92% |
| 8 |  SAN JOSE | 8,302 | 159 | 1.92% |
| 9 |  TACUAREMBO | 8,214 | 146 | 1.78% |
| 10 |  CERRO LARGO | 7,033 | 124 | 1.76% |

### Brasil (N con región = 8,371,800 de las top-5)
| # | Región | Total | Fatales | % fatal |
| --- | --- | --- | --- | --- |
| 1 | Sudeste | 3,966,948 | 71,777 | 1.81% |
| 2 | Sul | 2,021,902 | 25,525 | 1.26% |
| 3 | Centro-Oeste | 1,258,839 | 14,171 | 1.13% |
| 4 | Nordeste | 728,089 | 52,203 | 7.17% |
| 5 | Norte | 396,022 | 12,858 | 3.25% |
> ⚠️ Solo 5 regiones con datos (las demás tienen `region IS NULL`).

### España (N con región = 414,799 de las top-10)
| # | Región | Total | Fatales | % fatal |
| --- | --- | --- | --- | --- |
| 1 | Barcelona | 124,582 | 711 | 0.57% |
| 2 | Madrid | 101,433 | 698 | 0.69% |
| 3 | Málaga | 32,442 | 319 | 0.98% |
| 4 | Valencia | 31,897 | 398 | 1.25% |
| 5 | Sevilla | 28,912 | 364 | 1.26% |
| 6 | Alicante | 21,128 | 377 | 1.78% |
| 7 | Balears (Illes) | 20,483 | 276 | 1.35% |
| 8 | Murcia | 20,293 | 340 | 1.68% |
| 9 | Cádiz | 18,119 | 212 | 1.17% |
| 10 | Girona | 15,510 | 240 | 1.55% |

---
## Q7 — Tipos de accidente predominantes

**Query (dashboard/app.py):** GROUP BY u.pais, a.tipo_accidente WHERE tipo_accidente IS NOT NULL

### Brasil (N con tipo = 8,371,800)
| Tipo de accidente | Total | % |
| --- | --- | --- |
| DESCONHECIDO | 2,146,214 | 25.64% |
| COLISAO | 1,336,414 | 15.96% |
| COLISAO LATERAL | 822,092 | 9.82% |
| CHOQUE | 757,361 | 9.05% |
| COLISAO TRASEIRA | 653,284 | 7.80% |
| COLISAO FRONTAL | 562,975 | 6.72% |
| OUTROS ACIDENTES DE TRANSITO | 527,200 | 6.30% |
| NAO INFORMADO | 457,296 | 5.46% |
| COLISAO TRANSVERSAL | 334,893 | 4.00% |
| QUEDA | 237,825 | 2.84% |
| ATROPELAMENTO COM PEDESTRE | 218,960 | 2.62% |
| TOMBAMENTO | 108,046 | 1.29% |
| CAPOTAMENTO | 91,326 | 1.09% |
| ATROPELAMENTO COM ANIMAIS | 66,057 | 0.79% |
| ENGAVETAMENTO | 51,238 | 0.61% |

### España (N con tipo = 670,418)

> ⚠️ **Codificación DGT:** El campo `tipo_accidente` para España almacena el código numérico original del fichero DGT (columna `TIPO_ACCIDENTE`). No se aplicó decodificación en el ETL. Tabla de referencia: 1=Colisión frontal, 2=Colisión fronto-lateral, 3=Colisión lateral, 4=Alcance trasero, 5=Colisión múltiple, 6=Atropello de persona, 7=Salida de vía, 9=Vuelco, 10=Choque con obstáculo en calzada, 12=Caída en moto/bici, 15=Otro, 16=Choque con animal, 18=Incendio, 19=Peatón, 20=Sin determinar. Pendiente homologación de vocabulario con UY/BR.

| Código DGT | Descripción aprox. | Total | % |
| --- | --- | --- | --- |
| 2.0 | Colisión fronto-lateral | 141,643 | 21.13% |
| 4.0 | Alcance trasero | 115,571 | 17.24% |
| 7.0 | Salida de vía | 82,119 | 12.25% |
| 3.0 | Colisión lateral | 59,394 | 8.86% |
| 10.0 | Choque con obstáculo | 51,521 | 7.68% |
| 20.0 | Sin determinar | 34,467 | 5.14% |
| 19.0 | Peatón | 31,470 | 4.69% |
| 9.0 | Vuelco | 24,657 | 3.68% |
| 1.0 | Colisión frontal | 21,908 | 3.27% |
| 16.0 | Choque con animal | 19,965 | 2.98% |
| 6.0 | Atropello de persona | 17,244 | 2.57% |
| 12.0 | Caída en moto/bici | 16,284 | 2.43% |
| 5.0 | Colisión múltiple | 15,598 | 2.33% |
| 18.0 | Incendio | 13,224 | 1.97% |
| 15.0 | Otro | 9,101 | 1.36% |

### Uruguay (N con tipo = 224,694)

> ⚠️ El campo tipo_accidente en BD presenta artefactos de encoding Latin-1. Valores corregidos abajo.

| Tipo de accidente | Total | % |
| --- | --- | --- |
|  COLISIÓN ENTRE VEHÍCULOS | 146,010 | 64.98% |
|  CAÍDA | 25,942 | 11.55% |
|  DESPISTE | 25,187 | 11.21% |
|  ATROPELLO DE PEATÓN | 12,751 | 5.67% |
|  ATROPELLO DE ANIMALES | 7,987 | 3.55% |
|  COLISIÓN CON OBSTÁCULO EN CALZADA | 6,792 | 3.02% |
|  SIN DATOS | 23 | 0.01% |
|  COLISIÓN CON OBSTACULO EN CALZADA | 1 | 0.00% |
|  VUELCO | 1 | 0.00% |

---
## Q8 — Precipitación vs. % fatal (subconjunto enriquecido)

**Query (dashboard/app.py:500–524):** JOIN condicion_climatica ON a.id_clima

### Cobertura climática
| País | Total siniestros | Con datos clima | Cobertura % |
| --- | --- | --- | --- |
| Brasil | 8,371,800 | 43,571 | 0.5% |
| España | 670,418 | 0 | 0.0% |
| Uruguay | 224,694 | 15,767 | 7.0% |

### % fatal: Con lluvia vs Sin lluvia (sobre subconjunto con clima)
| País | N Con lluvia | % fatal lluvia | N Sin lluvia | % fatal seco | Diferencia pp |
| --- | --- | --- | --- | --- | --- |
| Brasil | 3,916 | 0.20% | 39,655 | 0.28% | -0.08 pp |
| Uruguay | 1,646 | 0.61% | 14,121 | 0.86% | -0.25 pp |

> **ES sin clima:** España no aporta datos a Q8 (cobertura climática 0%).
> **BR limitación:** RENAEST no distingue `grave` — la tasa fatal puede estar subestimada.

---
## Q9 — Consultas geoespaciales (MongoDB)

**Pipeline (dashboard/app.py:735):** agregaciones sobre colección `accidentes` (siniestros_nosql)

### Total documentos por país
| País | Documentos MongoDB |
| --- | --- |
| Brasil | 8,371,800 |
| España | 670,418 |
| Uruguay | 224,694 |

### Cobertura geoespacial (documentos con coordenadas)
| País | Con coordenadas |
| --- | --- |
| Brasil | 2,830,979 |
| Uruguay | 224,694 |

### Distribución de gravedad (MongoDB — muestra)
| País | fatal | grave | leve | solo_danos |
| --- | --- | --- | --- | --- |
| Brasil | 176,534 | 0 | 7,140,618 | 1,054,648 |
| España | 9,392 | 53,396 | 607,630 | 0 |
| Uruguay | 3,248 | 23,567 | 134,706 | 63,173 |

### Top tipos de accidente en MongoDB (top 10)
| País | Tipo | Total |
| --- | --- | --- |
| Brasil | DESCONHECIDO | 2,146,214 |
| Brasil | COLISAO | 1,336,414 |
| Brasil | COLISAO LATERAL | 822,092 |
| Brasil | CHOQUE | 757,361 |
| Brasil | COLISAO TRASEIRA | 653,284 |
| Brasil | COLISAO FRONTAL | 562,975 |
| Brasil | OUTROS ACIDENTES DE TRANSITO | 527,200 |
| Brasil | NAO INFORMADO | 457,296 |
| Brasil | COLISAO TRANSVERSAL | 334,893 |
| Brasil | QUEDA | 237,825 |

### Sample geoespacial — área metropolitana Montevideo (radio 0.5 km)
Se obtuvieron 5 documentos en el área de Montevideo (lat ~−34.90, lon ~−56.19).
```
{ pais: 'Uruguay', fecha: 2018-11-25, tipo_accidente: 'COLISION ENTRE VEHICULOS', gravedad: 'solo_danos' }
{ pais: 'Uruguay', fecha: 2018-06-10, tipo_accidente: 'COLISION ENTRE VEHICULOS', gravedad: 'grave' }
{ pais: 'Uruguay', fecha: 2018-03-05, tipo_accidente: 'COLISION ENTRE VEHICULOS', gravedad: 'leve' }
{ pais: 'Uruguay', fecha: 2018-12-10, tipo_accidente: 'COLISION ENTRE VEHICULOS', gravedad: 'leve' }
{ pais: 'Uruguay', fecha: 2018-11-19, tipo_accidente: 'COLISION ENTRE VEHICULOS', gravedad: 'solo_danos' }
```
> ⚠️ tipo_accidente muestra artefactos de encoding Latin-1 en MongoDB (mismo problema que en PostgreSQL). Valor correcto: 'COLISIÓN ENTRE VEHÍCULOS'.

> **Índice 2dsphere** sobre `ubicacion.coordenadas` activo. Consultas `$geoWithin` y `$near` operativas.

---
## Q10 — Impacto de COVID-19 en volumen y gravedad

**Query (dashboard/app.py:589):** baseline promedio 2018–2019, índice de disrupción 2020–2024

### Índice de disrupción vs baseline (promedio 2018–2019)

Fórmula: `(total_año / promedio_base - 1) × 100`

| Año | Brasil (%) | España (%) | Uruguay (%) |
| --- | --- | --- | --- |
| 2020 | 4.30 | -29.30 | -14.87 |
| 2021 | 17.02 | -12.92 | -7.80 |
| 2022 | 24.53 | -5.11 | 0.75 |
| 2023 | 33.11 | -1.83 | 1.86 |
| 2024 | 29.76 | -1.16 | 6.18 |

### Volumen anual 2018–2024 por país
| Año | Brasil | España | Uruguay |
| --- | --- | --- | --- |
| 2018 | 749,134 | 102,299 | 28,852 |
| 2019 | 1,031,973 | 104,080 | 27,608 |
| 2020 | 928,810 | 72,959 | 24,031 |
| 2021 | 1,042,122 | 89,862 | 26,027 |
| 2022 | 1,108,985 | 97,916 | 28,441 |
| 2023 | 1,185,420 | 101,306 | 28,754 |
| 2024 | 1,155,582 | 101,996 | 29,976 |

### Gravedad por período
#### Brasil
- **Pre-COVID:** fatal: 48,348 (2.7%), leve: 1,614,423 (90.6%), solo_danos: 118,336 (6.6%) (N=1,781,107)
- **Durante COVID:** fatal: 66,452 (2.2%), leve: 2,688,067 (87.3%), solo_danos: 325,398 (10.6%) (N=3,079,917)
- **Post-COVID:** fatal: 42,106 (1.8%), leve: 1,873,570 (80.0%), solo_danos: 425,326 (18.2%) (N=2,341,002)

#### España
- **Pre-COVID:** fatal: 2,847 (1.4%), grave: 15,703 (7.6%), leve: 187,829 (91.0%) (N=206,379)
- **Durante COVID:** fatal: 3,713 (1.4%), grave: 20,745 (8.0%), leve: 236,279 (90.6%) (N=260,737)
- **Post-COVID:** fatal: 2,832 (1.4%), grave: 16,948 (8.3%), leve: 183,522 (90.3%) (N=203,302)

#### Uruguay
- **Pre-COVID:** fatal: 862 (1.5%), grave: 5,411 (9.6%), leve: 34,141 (60.5%), solo_danos: 16,046 (28.4%) (N=56,460)
- **Durante COVID:** fatal: 1,164 (1.5%), grave: 8,029 (10.2%), leve: 47,261 (60.2%), solo_danos: 22,045 (28.1%) (N=78,499)
- **Post-COVID:** fatal: 783 (1.3%), grave: 6,561 (11.2%), leve: 34,826 (59.3%), solo_danos: 16,560 (28.2%) (N=58,730)

---
*Generado automáticamente el 2026-06-10 a partir del estado de producción.*
*Motor: PostgreSQL 15 + MongoDB 6 vía Docker local.*
