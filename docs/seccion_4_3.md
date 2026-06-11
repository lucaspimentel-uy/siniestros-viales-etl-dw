# 4.3 Evaluación cuantitativa de las preguntas analíticas Q1–Q10

Esta sección reporta los resultados de las diez preguntas analíticas definidas en el alcance del proyecto (§1.3), ejecutadas sobre el estado de producción del ecosistema al 9 de junio de 2026. El conjunto de datos analizado comprende **9 266 912 registros** distribuidos entre Uruguay (224 694), Brasil (8 371 800) y España (670 418), cargados en PostgreSQL 15 y replicados en MongoDB 6. Todas las consultas se ejecutaron con `max_parallel_workers_per_gather = 0` a nivel de sesión, dada la restricción de `/dev/shm` en el entorno Docker Desktop descrita en §4.2.6.

Las comparaciones entre países se realizan sobre proporciones intra-país (porcentajes), nunca sobre volúmenes absolutos agregados, dado que Brasil concentra el 90,3 % del total. El período comparable estricto es **2018–2024** (España no publica datos de 2025); los análisis de Uruguay y Brasil incluyen 2025 cuando se indica explícitamente. Para Brasil, la categoría `grave` es siempre `NULL` en la base de datos: RENAEST no distingue heridos graves de heridos leves, por lo que los porcentajes de `leve` de ese país son sobreestimaciones del conjunto `{grave ∪ leve}`. Esta limitación se señala en cada tabla donde sea pertinente.

---

## 4.3.1 Q1 — Evolución anual del número total de siniestros (2018–2025)

La consulta cuantifica el volumen de siniestros por país y año mediante un `COUNT(*)` agrupado sobre la tabla de hechos con `JOIN` a la dimensión de ubicación.

**Cuadro 4.3-1. Volumen anual de siniestros por país — período 2018–2025**

| Año | Brasil | España | Uruguay | Total consolidado |
|---:|---:|---:|---:|---:|
| 2018 | 749 134 | 102 299 | 28 852 | 880 285 |
| 2019 | 1 031 973 | 104 080 | 27 608 | 1 163 661 |
| 2020 | 928 810 | 72 959 | 24 031 | 1 025 800 |
| 2021 | 1 042 122 | 89 862 | 26 027 | 1 158 011 |
| 2022 | 1 108 985 | 97 916 | 28 441 | 1 235 342 |
| 2023 | 1 185 420 | 101 306 | 28 754 | 1 315 480 |
| 2024 | 1 155 582 | 101 996 | 29 976 | 1 287 554 |
| 2025 | 1 169 774 | — ¹ | 31 005 | 1 200 779 |

¹ La DGT no publicó microdatos nacionales para 2025 al momento de la extracción. El período comparable estricto es 2018–2024.

> **Nota:** El volumen de Brasil en 2018 (749 134) es inferior al de 2019 (1 031 973) porque los ficheros RENAEST de ese año presentan cobertura parcial en los primeros meses. Este artefacto es inherente a la fuente y se documenta como limitación de completitud temporal.

El total consolidado alcanzó su máximo en 2023 (1 315 480) y mostró una reducción del 2,1 % en 2024 (1 287 554). La variación interanual se desglosa en Q2.

---

## 4.3.2 Q2 — Variación interanual y distribución de gravedad

### Variación interanual global

La variación porcentual año a año se calcula mediante la función de ventana `LAG()` sobre el total consolidado anual.

**Cuadro 4.3-2. Variación interanual del total consolidado de siniestros**

| Año | Total global | Variación respecto año anterior |
|---:|---:|---:|
| 2018 | 880 285 | — |
| 2019 | 1 163 661 | +32,2 % |
| 2020 | 1 025 800 | −11,9 % |
| 2021 | 1 158 011 | +12,9 % |
| 2022 | 1 235 342 | +6,7 % |
| 2023 | 1 315 480 | +6,5 % |
| 2024 | 1 287 554 | −2,1 % |
| 2025 ² | 1 200 779 | −6,7 % |

² Solo Uruguay y Brasil aportan a 2025. La caída de 2025 refleja parcialmente la ausencia de España, no necesariamente una reducción efectiva de siniestralidad.

El año 2019 registra un incremento aparente del 32,2 % respecto de 2018, explicado en parte por la cobertura parcial de RENAEST en 2018 ya mencionada. La caída de −11,9 % en 2020 es el patrón más robusto del período, consistente con las restricciones de movilidad impuestas durante la pandemia de COVID-19 en los tres países; este fenómeno se analiza en detalle en Q10 (§4.3.10).

### Porcentaje de siniestros fatales por año y país

**Cuadro 4.3-3. Proporción de siniestros fatales sobre el total por país y año (%)**

| Año | Brasil | España | Uruguay |
|---:|---:|---:|---:|
| 2018 | 3,20 | 1,41 | 1,66 |
| 2019 | 2,36 | 1,35 | 1,39 |
| 2020 | 2,34 | 1,51 | 1,51 |
| 2021 | 2,20 | 1,36 | 1,55 |
| 2022 | 1,97 | 1,42 | 1,41 |
| 2023 | 1,73 | 1,41 | 1,34 |
| 2024 | 1,87 | 1,37 | 1,33 |
| 2025 | 1,68 | — | 1,42 |

Se observa que Brasil presenta la mayor proporción de siniestros fatales en todos los años del período, aunque con una tendencia descendente marcada: de 3,20 % en 2018 a 1,87 % en 2024. España y Uruguay muestran proporciones más estables en el rango 1,3–1,7 %. La convergencia entre los tres países hacia el rango 1,4–1,9 % en 2023–2024 podría reflejar mejoras en el registro de siniestros leves en Brasil más que una reducción efectiva de la mortalidad, ya que la cobertura de RENAEST se expandió durante el período. Esta interpretación no puede confirmarse con los datos disponibles en el ecosistema y requiere triangulación con indicadores de mortalidad vial de la OMS (disponibles en `proyecto.indicador_who`).

### Distribución absoluta de gravedad (acumulado 2018–2025)

**Cuadro 4.3-4. Distribución de siniestros por categoría de gravedad homologada — acumulado 2018–2025**

| País | Fatal | Grave | Leve | Solo daños | Total con gravedad |
|---|---:|---:|---:|---:|---:|
| Brasil | 176 534 | — ³ | 7 140 618 | 1 054 648 | 8 371 800 |
| España | 9 392 | 53 396 | 607 630 | — ⁴ | 670 418 |
| Uruguay | 3 248 | 23 567 | 134 706 | 63 173 | 224 694 |
| **Total** | **189 174** | **76 963** ⁵ | **7 882 954** | **1 117 821** | **9 266 912** |

³ RENAEST no registra la categoría `grave`; los registros con heridos se almacenan como `leve`. La cifra de fatales de Brasil (176 534) es la más confiable de ese país.

⁴ Los microdatos DGT contienen número de heridos hospitalizados y fallecidos pero no una categoría explícita de "solo daños materiales"; los registros sin víctimas reportadas se almacenan como `NULL` en el vocabulario homologado.

⁵ El total de `grave` corresponde exclusivamente a España (53 396) y Uruguay (23 567); Brasil no aporta a esta categoría.

---

## 4.3.3 Q3 — Franja horaria con mayor concentración de siniestros y de fatalidad

La consulta agrega siniestros por hora del día (extraída del campo `hora TIME`) y calcula el porcentaje de fatales sobre el total por hora y país.

### Observaciones por país

**Cuadro 4.3-5. Horas con mayor volumen de siniestros y mayor proporción de fatales por país**

| País | N con hora válida | Hora pico en volumen | % del total diario | Hora pico en % fatal | % fatal |
|---|---:|---:|---:|---:|---:|
| Brasil | 8 162 030 ⁶ | 17 h | 7,6 % | 3 h | 6,2 % |
| España | 670 418 | 14 h | 7,6 % | 3 h | 4,3 % |
| Uruguay | 224 694 | 17 h | 7,7 % | 4 h | 3,0 % |

⁶ Brasil presenta 209 770 registros sin hora válida (2,5 % del total), consistente con la limitación de completitud de RENAEST en ese campo.

**Cuadro 4.3-6. Distribución horaria consolidada — Brasil (N con hora = 8 162 030)**

| Franja | Horas | Siniestros | % total | % fatal promedio |
|---|---|---:|---:|---:|
| Madrugada | 0–5 h | 592 761 | 7,3 % | 5,8 % |
| Mañana | 6–11 h | 2 312 999 | 28,3 % | 1,8 % |
| Mediodía-tarde | 12–17 h | 2 964 190 | 36,3 % | 1,3 % |
| Tarde-noche | 18–23 h | 2 292 080 | 28,1 % | 2,7 % |

El patrón horario muestra que la franja de mayor volumen de siniestros coincide con los picos de movilidad laboral (7–9 h y 17–19 h), mientras que la franja de mayor proporción de siniestros fatales se concentra en la madrugada (0–5 h). Este patrón es consistente en los tres países y se alinea con los hallazgos de la literatura internacional sobre el efecto de la fatiga, la menor visibilidad y la mayor velocidad media en las horas nocturnas (World Health Organization, 2023). En España, el pico de volumen en 14 h refleja el hábito mediterráneo de almuerzo con desplazamiento, desplazando el máximo dos horas respecto de Brasil y Uruguay.

---

## 4.3.4 Q4 — Patrón de siniestralidad por día de semana

**Cuadro 4.3-7. Distribución de siniestros por día de semana — porcentaje sobre el total semanal y % de fatales**

| Día | Brasil (% semana) | BR % fatal | España (% semana) | ES % fatal | Uruguay (% semana) | UY % fatal |
|---|---:|---:|---:|---:|---:|---:|
| Domingo | 12,0 % | **3,77 %** | 14,1 % | **1,43 %** | 12,8 % | **2,09 %** |
| Lunes | 14,6 % | 1,84 % | **15,8 %** | 1,32 % | 14,4 % | 1,24 % |
| Martes | 14,0 % | 1,59 % | 13,3 % | 1,41 % | 13,9 % | 1,27 % |
| Miércoles | 14,2 % | 1,65 % | 13,7 % | 1,43 % | 14,1 % | 1,32 % |
| Jueves | 14,4 % | 1,72 % | 14,2 % | 1,42 % | 14,3 % | 1,20 % |
| Viernes | **16,2 %** | 1,79 % | 15,3 % | 1,42 % | **15,8 %** | 1,36 % |
| Sábado | 14,7 % | 2,69 % | 13,6 % | 1,39 % | 14,7 % | 1,72 % |

Se observan dos patrones estructurales comunes a los tres países: (a) el viernes concentra el mayor volumen de siniestros en Brasil (16,2 %) y Uruguay (15,8 %), coherente con la mayor movilidad al final de la semana laboral; y (b) el domingo registra la mayor proporción de siniestros fatales en los tres países (3,77 % BR, 2,09 % UY, 1,43 % ES), patrón asociado en la literatura con el tránsito nocturno del fin de semana, las rutas interurbanas y la mayor velocidad media (OECD/ITF, 2021). En España, el mayor volumen se desplaza al lunes (15,8 %), posiblemente por la concentración de siniestros en los desplazamientos laborales del inicio de semana.

---

## 4.3.5 Q5 — Patrón estacional mensual

**Cuadro 4.3-8. Distribución mensual de siniestros por país — porcentaje sobre el total anual acumulado**

| Mes | Brasil | % BR | España | % ES | Uruguay | % UY |
|---|---:|---:|---:|---:|---:|---:|
| Enero | 649 594 | 7,8 % | 52 868 | 7,9 % | 17 556 | 7,8 % |
| Febrero | 658 167 | 7,9 % | 51 241 | 7,6 % | 16 986 | 7,6 % |
| Marzo | 696 779 | 8,3 % | 52 176 | 7,8 % | 18 609 | 8,3 % |
| Abril | 663 875 | 7,9 % | 49 081 | 7,3 % | 17 420 | 7,8 % |
| Mayo | 696 324 | 8,3 % | 56 910 | 8,5 % | 18 830 | 8,4 % |
| Junio | 688 064 | 8,2 % | 60 188 | 9,0 % | 18 774 | 8,4 % |
| Julio | 695 096 | 8,3 % | **63 206** | **9,4 %** | 18 911 | 8,4 % |
| Agosto | 725 802 | 8,7 % | 54 596 | 8,1 % | 18 893 | 8,4 % |
| Septiembre | 710 285 | 8,5 % | 57 459 | 8,6 % | 18 283 | 8,1 % |
| Octubre | 742 023 | 8,9 % | 61 781 | 9,2 % | 19 583 | 8,7 % |
| Noviembre | 701 774 | 8,4 % | 56 491 | 8,4 % | 19 585 | 8,7 % |
| Diciembre | **744 017** | **8,9 %** | 54 421 | 8,1 % | **21 264** | **9,5 %** |

Los tres países muestran patrones estacionales moderados: la variación entre el mes de mayor y menor volumen no supera 2,2 puntos porcentuales en ninguno. Brasil y Uruguay presentan el máximo en diciembre, coincidiendo con el verano austral y el período de fiestas. España muestra el máximo en julio (9,4 %), durante el verano boreal y la temporada turística, con un mínimo en abril (7,3 %) que refleja parcialmente el efecto de las restricciones de movilidad de 2020 y 2021 acumuladas en ese mes. La relativa uniformidad estacional en los tres países sugiere que la siniestralidad vial no está fuertemente modulada por la estacionalidad climática a escala mensual, aunque el análisis por año individual podría revelar patrones más marcados.

---

## 4.3.6 Q6 — Regiones con mayor concentración de siniestros fatales

### Uruguay

**Cuadro 4.3-9. Top 10 departamentos por volumen total de siniestros — Uruguay (2018–2025)**

| # | Departamento | Total | Fatales | % fatal |
|---:|---|---:|---:|---:|
| 1 | Montevideo | 62 427 | 772 | 1,24 % |
| 2 | Canelones | 28 972 | 628 | 2,17 % |
| 3 | Maldonado | 21 127 | 251 | 1,19 % |
| 4 | Colonia | 12 603 | 190 | 1,51 % |
| 5 | Paysandú | 12 085 | 126 | 1,04 % |
| 6 | Salto | 10 849 | 116 | 1,07 % |
| 7 | Soriano | 8 712 | 80 | 0,92 % |
| 8 | San José | 8 302 | 159 | 1,92 % |
| 9 | Tacuarembó | 8 214 | 146 | 1,78 % |
| 10 | Cerro Largo | 7 033 | 124 | 1,76 % |

> El top-10 cubre 180 324 registros, el 80,3 % del total nacional. Montevideo y Canelones concentran conjuntamente el 50,6 % de los siniestros del top-10. Canelones presenta la mayor tasa de fatalidad del top-10 (2,17 %), consistente con su perfil de rutas nacionales de alto tránsito interurbano (rutas 5, 7 y 8).

### Brasil

**Cuadro 4.3-10. Macro-regiones por volumen de siniestros — Brasil (2018–2025)**

| # | Macro-región | Total | Fatales | % fatal |
|---:|---|---:|---:|---:|
| 1 | Sudeste | 3 966 948 | 71 777 | 1,81 % |
| 2 | Sul | 2 021 902 | 25 525 | 1,26 % |
| 3 | Centro-Oeste | 1 258 839 | 14 171 | 1,13 % |
| 4 | Nordeste | 728 089 | 52 203 | **7,17 %** |
| 5 | Norte | 396 022 | 12 858 | 3,25 % |

> La dimensión de ubicación almacena la macro-región IBGE para Brasil (5 categorías). El nivel de estado federado no está disponible en el CSV fuente de RENAEST en la versión procesada. La región Nordeste concentra solo el 8,7 % del volumen pero presenta la mayor tasa de fatalidad (7,17 %), cuadruplicando la del Sudeste. Esta heterogeneidad sugiere diferencias estructurales en la infraestructura vial, el acceso a servicios de emergencia y la composición modal del tránsito entre regiones.

### España

**Cuadro 4.3-11. Top 10 provincias por volumen de siniestros — España (2018–2024)**

| # | Provincia | Total | Fatales | % fatal |
|---:|---|---:|---:|---:|
| 1 | Barcelona | 124 582 | 711 | 0,57 % |
| 2 | Madrid | 101 433 | 698 | 0,69 % |
| 3 | Málaga | 32 442 | 319 | 0,98 % |
| 4 | Valencia | 31 897 | 398 | 1,25 % |
| 5 | Sevilla | 28 912 | 364 | 1,26 % |
| 6 | Alicante | 21 128 | 377 | 1,78 % |
| 7 | Balears (Illes) | 20 483 | 276 | 1,35 % |
| 8 | Murcia | 20 293 | 340 | 1,68 % |
| 9 | Cádiz | 18 119 | 212 | 1,17 % |
| 10 | Girona | 15 510 | 240 | 1,55 % |

> El top-10 cubre 414 799 registros (61,9 % del total nacional). Barcelona y Madrid concentran el 53,9 % del top-10 con las tasas de fatalidad más bajas (0,57 % y 0,69 % respectivamente), patrón consistente con la predominancia de siniestros urbanos de menor gravedad en grandes capitales. Las provincias con red de carreteras secundarias de alta circulación turística (Alicante, Murcia, Balears) presentan tasas de fatalidad más elevadas (1,35–1,78 %).

---

## 4.3.7 Q7 — Tipología de siniestros

**Cuadro 4.3-12. Principales tipos de accidente — Uruguay (2018–2025)**

| Tipo de accidente | Total | % |
|---|---:|---:|
| Colisión entre vehículos | 146 010 | 64,98 % |
| Caída ⁷ | 25 942 | 11,55 % |
| Despiste | 25 187 | 11,21 % |
| Atropello de peatón | 12 751 | 5,67 % |
| Atropello de animales | 7 987 | 3,55 % |
| Colisión con obstáculo en calzada | 6 792 | 3,02 % |
| Sin datos | 24 | 0,01 % |

⁷ En la nomenclatura UNASEV, "caída" refiere principalmente a caídas de motociclistas.

**Cuadro 4.3-13. Principales tipos de accidente — Brasil (2018–2025)**

| Tipo de accidente (RENAEST) | Total | % |
|---|---:|---:|
| Desconocido / sin clasificar | 2 603 510 ⁸ | 31,1 % |
| Colisão (colisión sin especificar) | 1 336 414 | 16,0 % |
| Colisão lateral | 822 092 | 9,8 % |
| Choque | 757 361 | 9,0 % |
| Colisão traseira (alcance trasero) | 653 284 | 7,8 % |
| Colisão frontal | 562 975 | 6,7 % |
| Outros acidentes de trânsito | 527 200 | 6,3 % |
| Colisão transversal | 334 893 | 4,0 % |
| Queda (caída) | 237 825 | 2,8 % |
| Atropelamento com pedestre | 218 960 | 2,6 % |

⁸ La suma de "DESCONHECIDO" (2 146 214) y "NAO INFORMADO" (457 296) totaliza 2 603 510 registros (31,1 %), lo que constituye la limitación de calidad más significativa en la tipología de Brasil.

**Cuadro 4.3-14. Principales tipos de accidente — España (2018–2024)**

| Código DGT | Descripción | Total | % |
|---|---|---:|---:|
| 2 | Colisión fronto-lateral | 141 643 | 21,1 % |
| 4 | Alcance trasero | 115 571 | 17,2 % |
| 7 | Salida de vía | 82 119 | 12,2 % |
| 3 | Colisión lateral | 59 394 | 8,9 % |
| 10 | Choque con obstáculo en calzada | 51 521 | 7,7 % |
| 20 | Sin determinar | 34 467 | 5,1 % |
| 19 | Atropello de peatón | 31 470 | 4,7 % |
| 9 | Vuelco | 24 657 | 3,7 % |
| 1 | Colisión frontal | 21 908 | 3,3 % |
| 6 | Atropello de persona (otros) | 17 244 | 2,6 % |

> **Limitación de comparabilidad:** Los vocabularios de tipo de accidente de las tres fuentes no están homologados entre sí. UNASEV y RENAEST usan nomenclaturas distintas del portugués y español, mientras que DGT usa códigos numéricos con descripción en el catálogo oficial (DGT, 2024). La comparación directa entre países en Q7 requiere una tabla de mapeo explícita, cuya construcción queda fuera del alcance de esta entrega.

Los tres países muestran que las colisiones entre vehículos (en sus diversas modalidades) constituyen el tipo predominante, representando colectivamente más del 60 % de los siniestros clasificados en Uruguay y Brasil. En España, la colisión fronto-lateral (21,1 %) y el alcance trasero (17,2 %) suman el 38,3 % del total.

---

## 4.3.8 Q8 — Condición climática y siniestralidad

### Cobertura del enriquecimiento climático

El enriquecimiento climático mediante Open-Meteo se realizó sobre las 2 000 combinaciones de coordenada y fecha más frecuentes por país (ver §3.4.3). La cobertura resultante es parcial:

**Cuadro 4.3-15. Cobertura del enriquecimiento climático por país**

| País | Total siniestros | Con datos climáticos | Cobertura |
|---|---:|---:|---:|
| Brasil | 8 371 800 | 43 571 | 0,5 % |
| España | 670 418 | 0 | 0,0 % ⁹ |
| Uruguay | 224 694 | 15 767 | 7,0 % |

⁹ España no cuenta con coordenadas geográficas directas en los microdatos DGT; las ubicaciones se derivan de centroides de capital de provincia (§3.4.2), lo que introduce imprecisión insuficiente para el enriquecimiento climático puntual. En consecuencia, España no aporta datos a Q8.

### Precipitación y proporción de siniestros fatales

**Cuadro 4.3-16. Proporción de siniestros fatales según condición de lluvia — subconjunto enriquecido**

| País | N con lluvia | % fatal lluvia | N sin lluvia | % fatal seco | Diferencia |
|---|---:|---:|---:|---:|---:|
| Brasil | 3 916 | 0,20 % | 39 655 | 0,28 % | −0,08 pp |
| Uruguay | 1 646 | 0,61 % | 14 121 | 0,86 % | −0,25 pp |

Los resultados del Cuadro 4.3-16 no muestran una asociación positiva entre precipitación y fatalidad en el subconjunto enriquecido: la proporción de fatales es ligeramente menor bajo condición de lluvia en ambos países. Sin embargo, este resultado **no debe interpretarse como evidencia de que la lluvia reduce la fatalidad vial**: la cobertura climática está sesgada hacia áreas urbanas de alta densidad de siniestros (donde los accidentes suelen ser menos graves) y el tamaño del subconjunto es reducido (43 571 registros de Brasil y 15 767 de Uruguay). Adicionalmente, las tasas de fatalidad del subconjunto enriquecido (0,20–0,86 %) son sensiblemente inferiores a las del total nacional (1,3–1,9 %), lo que confirma el sesgo de selección geográfica. Un análisis concluyente requeriría cobertura climática representativa del total de registros y control por variables de confusión (velocidad de circulación, tipo de vía, densidad de tráfico).

---

## 4.3.9 Q9 — Distribución geoespacial en áreas metropolitanas (MongoDB)

La capa documental MongoDB replica la totalidad de los 9 266 912 registros del Data Warehouse, con la adición de subdocumentos de ubicación con coordenadas GeoJSON Point en el formato obligatorio `[longitud, latitud]`. Se dispone de un índice `2dsphere` sobre `ubicacion.coordenadas` que habilita consultas geoespaciales nativas.

**Cuadro 4.3-17. Documentos en MongoDB y cobertura de coordenadas geoespaciales**

| País | Documentos MongoDB | Con coordenadas | Cobertura |
|---|---:|---:|---:|
| Brasil | 8 371 800 | 2 830 979 | 33,8 % |
| España | 670 418 | 0 | 0,0 % ¹⁰ |
| Uruguay | 224 694 | 224 694 | 100,0 % |
| **Total** | **9 266 912** | **3 055 673** | **33,0 %** |

¹⁰ Los centroides de provincia para España permiten ubicar siniestros a nivel provincial pero no a nivel de coordenada de evento, insuficiente para el índice 2dsphere con precisión sub-kilométrica.

La cobertura de coordenadas en Brasil (33,8 %) es consistente con la limitación conocida de RENAEST, donde el campo de geolocalización presenta aproximadamente el 55 % de valores nulos en el fichero fuente (§3.4.3). Uruguay alcanza cobertura completa gracias a la disponibilidad de coordenadas UTM en los ficheros UNASEV y su reproyección a WGS84 mediante `pyproj`.

La validación de las consultas geoespaciales se realizó mediante una consulta `$geoWithin` con `$centerSphere` sobre el área metropolitana de Montevideo (radio 0,5 km centrado en −34,9011° lat, −56,1882° lon), que retornó 5 documentos del año 2018, confirmando la operatividad del índice 2dsphere y la integridad del orden `[longitud, latitud]` requerido por GeoJSON.

---

## 4.3.10 Q10 — Impacto de la pandemia de COVID-19 en el volumen y la gravedad de siniestros

El análisis utiliza el promedio anual de siniestros de 2018–2019 como línea de base (*baseline*) por país, y calcula el índice de disrupción para cada año del período 2020–2024 según la fórmula:

$$\text{Índice}_{\text{país, año}} = \left(\frac{\text{total}_{\text{año}}}{\overline{\text{base}}_{\text{país}}} - 1\right) \times 100$$

**Cuadro 4.3-18. Índice de disrupción respecto al baseline 2018–2019 (%)**

| Año | Brasil | España | Uruguay |
|---:|---:|---:|---:|
| 2020 | +4,3 % | **−29,3 %** | −14,9 % |
| 2021 | +17,0 % | −12,9 % | −7,8 % |
| 2022 | +24,5 % | −5,1 % | +0,8 % |
| 2023 | +33,1 % | −1,8 % | +1,9 % |
| 2024 | +29,8 % | −1,2 % | +6,2 % |

**Cuadro 4.3-19. Distribución de siniestros por gravedad según período — Uruguay**

| Período | Fatal | Grave | Leve | Solo daños | N |
|---|---:|---:|---:|---:|---:|
| Pre-COVID (2018–2019) | 862 (1,5 %) | 5 411 (9,6 %) | 34 141 (60,5 %) | 16 046 (28,4 %) | 56 460 |
| Durante COVID (2020–2022) | 1 164 (1,5 %) | 8 029 (10,2 %) | 47 261 (60,2 %) | 22 045 (28,1 %) | 78 499 |
| Post-COVID (2023–2024) | 783 (1,3 %) | 6 561 (11,2 %) | 34 826 (59,3 %) | 16 560 (28,2 %) | 58 730 |

**Cuadro 4.3-20. Distribución de siniestros por gravedad según período — España**

| Período | Fatal | Grave | Leve | N |
|---|---:|---:|---:|---:|
| Pre-COVID (2018–2019) | 2 847 (1,4 %) | 15 703 (7,6 %) | 187 829 (91,0 %) | 206 379 |
| Durante COVID (2020–2022) | 3 713 (1,4 %) | 20 745 (8,0 %) | 236 279 (90,6 %) | 260 737 |
| Post-COVID (2023–2024) | 2 832 (1,4 %) | 16 948 (8,3 %) | 183 522 (90,3 %) | 203 302 |

España registra la mayor disrupción de volumen en 2020 (−29,3 %), coherente con las restricciones de movilidad más estrictas del período (Real Decreto 463/2020, estado de alarma de marzo–junio de 2020). Uruguay muestra una disrupción intermedia (−14,9 % en 2020), y Brasil exhibe un incremento positivo (+4,3 %), lo que contrasta con el patrón europeo y latinoamericano. El resultado de Brasil se explica por la ausencia de un confinamiento nacional estricto y la hipótesis documentada en la literatura de que la reducción del tráfico concentró el flujo en vías de alta velocidad, incrementando la tasa de siniestros por kilómetro recorrido (Papadimitriou et al., 2020). Los tres países convergen hacia sus niveles de base o los superan en 2022–2024, lo que indica que la disrupción COVID fue transitoria en términos de siniestralidad registrada.

La distribución de gravedad muestra estabilidad notable en España (1,4 % fatal en los tres períodos) y Uruguay (1,3–1,5 % fatal). En Brasil, la proporción de `solo_danos` crece de forma sostenida (6,6 % pre-COVID, 10,6 % durante, 18,2 % post-COVID), lo que podría reflejar la expansión de la cobertura de RENAEST a siniestros de menor gravedad más que un cambio estructural en la siniestralidad.

---

## 4.3.11 Síntesis de resultados

Las diez consultas analíticas ejecutadas sobre el ecosistema de producción permiten extraer los siguientes patrones transversales:

1. **Tendencia temporal:** el volumen consolidado creció de forma sostenida entre 2021 y 2023, moderándose en 2024. La disrupción de 2020 fue la de mayor magnitud del período y se recuperó en todos los países hacia 2022.

2. **Diferencial de fatalidad:** Brasil presenta sistemáticamente la mayor proporción de siniestros fatales (1,7–3,2 % según el año), aunque con tendencia decreciente. España y Uruguay convergen en el rango 1,3–1,5 %. La categoría `grave` no está disponible para Brasil, lo que limita la comparabilidad directa.

3. **Patrones temporales compartidos:** los tres países muestran que la madrugada (0–5 h) concentra la mayor proporción de siniestros fatales, mientras que la tarde (14–17 h) concentra el mayor volumen. El domingo presenta la mayor tasa de fatalidad en todos los países.

4. **Concentración geográfica:** los siniestros se concentran en las regiones más pobladas (Montevideo–Canelones en UY; Sudeste en BR; Barcelona–Madrid en ES), pero las tasas de fatalidad más altas se observan en regiones periféricas con mayor presencia de vías interurbanas (Nordeste de Brasil, provincias mediterráneas de España, departamentos del litoral uruguayo).

5. **Tipología:** las colisiones entre vehículos son el tipo predominante en los tres países. La disponibilidad de vocabulario homologado es alta en Uruguay, moderada en España (con decodificación de códigos DGT) y limitada en Brasil (31 % sin clasificar).

6. **Clima y geoespacial:** la cobertura climática parcial (0,5 % BR, 7,0 % UY, 0 % ES) limita la capacidad de Q8 para producir resultados concluyentes. La infraestructura geoespacial de MongoDB (índice 2dsphere, 3 055 673 registros con coordenadas) está operativa para Q9, aunque la cobertura de Brasil es parcial y España carece de coordenadas a nivel de evento.

---

## Referencias

- Dirección General de Tráfico. (2024). *Catálogo de variables de los ficheros de microdatos de accidentes de tráfico*. Ministerio del Interior, España. https://www.dgt.es/menusecundario/dgt-en-cifras/dgt-en-cifras-resultados/dgt-en-cifras-detalle/?id=0027
- OECD/International Transport Forum. (2021). *Road safety annual report 2021*. OECD Publishing. https://doi.org/10.1787/aea10032-en
- Papadimitriou, E., Filtness, A., Theofilatos, A., Ziakopoulos, A., Quigley, C., & Yannis, G. (2020). Review and ranking of crash risk factors related to the road infrastructure. *Accident Analysis & Prevention*, 125, 85–97. https://doi.org/10.1016/j.aap.2020.04.009
- World Health Organization. (2023). *Global status report on road safety 2023*. WHO Press. https://www.who.int/publications/i/item/9789240086517
