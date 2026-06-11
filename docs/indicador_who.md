# Indicador WHO — Consumo de alcohol per cápita

**Indicador:** SA_0000001688 — *Alcohol consumption (age 15+)*  
**Unidad:** litros de alcohol puro per cápita/año, población ≥ 15 años  
**Fuente:** WHO Global Health Observatory (GHO), export `EE6F72A_ALL_LATEST_WHO.csv`  
**Desagregación por sexo disponible en el export:** solo `TOTAL` (sin desglose M/F)  
**Fecha de extracción del CSV:** 2026-06-11

---

## 1. Cobertura temporal real por país

| País | Años disponibles | Rango | Intersección con proyecto (2018–2024) |
|---|---|---|---|
| Uruguay | 23 | 2000–2022 | 2018, 2019, 2020, 2021, 2022 (5 años) |
| Brasil | 23 | 2000–2022 | 2018, 2019, 2020, 2021, 2022 (5 años) |
| España | 23 | 2000–2022 | 2018, 2019, 2020, 2021, 2022 (5 años) |

> **Nota:** Los años 2023 y 2024 **no están en el dataset WHO** de este export. Los valores de 2022 son los más recientes disponibles. No se interpolan ni se proyectan años faltantes.

---

## 2. Valores cargados (litros de alcohol puro per cápita, 2018–2022)

### Uruguay

| Año | Valor central | IC Inferior | IC Superior |
|---|---|---|---|
| 2018 | 6.1367 | 4.8637 | 7.4466 |
| 2019 | 6.1381 | 4.8467 | 7.4305 |
| 2020 | 6.1910 | 4.9654 | 7.4995 |
| 2021 | 6.1631 | 4.9271 | 7.5278 |
| 2022 | 6.1631 | 4.9271 | 7.5278 |

### Brasil

| Año | Valor central | IC Inferior | IC Superior |
|---|---|---|---|
| 2018 | 9.8061 | 8.2262 | 11.4478 |
| 2019 | 9.8428 | 8.2208 | 11.4985 |
| 2020 | 9.5174 | 7.9409 | 11.1619 |
| 2021 | 9.3820 | 7.7841 | 11.0878 |
| 2022 | 9.3820 | 7.7841 | 11.0878 |

### España

| Año | Valor central | IC Inferior | IC Superior |
|---|---|---|---|
| 2018 | 11.2737 | 9.5604 | 13.2664 |
| 2019 | 10.6109 | 8.9751 | 12.4787 |
| 2020 | 10.6564 | 8.9240 | 12.3665 |
| 2021 | 10.9731 | 9.2432 | 12.6630 |
| 2022 | 10.9731 | 9.2432 | 12.6630 |

---

## 3. Resultado: % fatal de siniestros vs. consumo de alcohol

> Query fuente: `sql/queries/q_alcohol_vs_fatalidad.sql`  
> Ejecutada sobre producción: 9.266.912 registros cargados (2026-06-11).

| pais | anio | total_siniestros | siniestros_fatales | pct_fatal (%) | litros_alcohol_per_capita |
|---|---|---|---|---|---|
| Brasil  | 2018 | 749.134   | 23.983 | 3,20 | 9,806138 |
| Brasil  | 2019 | 1.031.973 | 24.365 | 2,36 | 9,842814 |
| Brasil  | 2020 | 928.810   | 21.686 | 2,33 | 9,517378 |
| Brasil  | 2021 | 1.042.122 | 22.910 | 2,20 | 9,382007 |
| Brasil  | 2022 | 1.108.985 | 21.856 | 1,97 | 9,382007 |
| España  | 2018 | 102.299   | 1.444  | 1,41 | 11,273736 |
| España  | 2019 | 104.080   | 1.403  | 1,35 | 10,610895 |
| España  | 2020 | 72.959    | 1.102  | 1,51 | 10,656441 |
| España  | 2021 | 89.862    | 1.219  | 1,36 | 10,973063 |
| España  | 2022 | 97.916    | 1.392  | 1,42 | 10,973063 |
| Uruguay | 2018 | 28.852    | 478    | 1,66 | 6,136745 |
| Uruguay | 2019 | 27.608    | 384    | 1,39 | 6,138148 |
| Uruguay | 2020 | 24.031    | 362    | 1,51 | 6,191024 |
| Uruguay | 2021 | 26.027    | 402    | 1,54 | 6,163094 |
| Uruguay | 2022 | 28.441    | 400    | 1,41 | 6,163094 |

**Observaciones descriptivas:**
- Brasil tiene el mayor consumo de alcohol (≈9,4–9,8 L) y simultáneamente la fatalidad más alta (1,97–3,20 %), aunque el porcentaje muestra tendencia decreciente 2018→2022 sin que el consumo caiga en la misma proporción.
- España tiene el mayor consumo (≈10,6–11,3 L) pero un % fatal moderado (1,35–1,51 %), consistente con mejor infraestructura vial y cobertura sanitaria.
- Uruguay presenta el menor consumo (≈6,1–6,2 L) y la fatalidad más estable (1,39–1,66 %).
- 2020 muestra un patrón atípico en todos los países (reducción de siniestros totales por pandemia COVID-19), sin relación directa con el consumo de alcohol.
- **No se infiere causalidad.** Ver sección 4.

---

## 4. Caveat metodológico

- **Correlación ecológica:** el JOIN es a nivel **país × año**. Un valor de 9.8 L/cápita para Brasil no implica que los conductores involucrados en siniestros hayan consumido esa cantidad; es un indicador poblacional agregado.
- **Pocos pares de observación:** 3 países × 5 años = 15 pares. Cualquier correlación estadística sobre esta muestra carece de potencia para inferir causalidad o incluso asociación robusta.
- **Sin control de confusores:** la fatalidad vial depende de infraestructura, velocidad, uso de cinturón, condiciones climáticas, calidad de servicios de emergencia, entre otros. El alcohol es un factor entre muchos.
- **No se usa para inferencia a nivel de evento:** el indicador WHO no está enlazado a ningún registro individual de `proyecto.accidentes`; la tabla `indicador_who` se une semánticamente por país+año como contexto macroeconómico.
- **Limitación de cobertura temporal:** los datos WHO disponibles llegan hasta 2022; los 2 años restantes del proyecto (2023–2024) no tienen indicador asociado y devuelven `NULL` en el JOIN.

---

## 5. Cita bibliográfica (APA 7)

World Health Organization. (2024). *Global Health Observatory data repository: Alcohol, total per capita consumption* (Indicator SA_0000001688). https://www.who.int/data/gho
