-- DDL: proyecto.indicador_who (schema ampliado)
-- Supersede la definición minimalista de init.sql.
-- Ejecutar una sola vez sobre la BD; es idempotente gracias a DROP IF EXISTS.

BEGIN;

DROP TABLE IF EXISTS proyecto.indicador_who CASCADE;

CREATE TABLE proyecto.indicador_who (
    id               SERIAL PRIMARY KEY,
    pais             VARCHAR(30)  NOT NULL,
    anio             INT          NOT NULL CHECK (anio >= 2000 AND anio <= 2030),
    indicador_cod    VARCHAR(30)  NOT NULL,
    indicador_nombre VARCHAR(120) NOT NULL,
    valor            NUMERIC(10,6),
    valor_ic_inf     NUMERIC(10,6),
    valor_ic_sup     NUMERIC(10,6),
    unidad           VARCHAR(80)  NOT NULL DEFAULT 'litros_alcohol_puro_per_capita',
    sexo             VARCHAR(10)  NOT NULL DEFAULT 'TOTAL',
    fuente           VARCHAR(40)  NOT NULL DEFAULT 'WHO GHO',
    fecha_extraccion TIMESTAMP    NOT NULL DEFAULT NOW(),
    UNIQUE (pais, anio, indicador_cod, sexo)
);

COMMENT ON TABLE proyecto.indicador_who IS
  'Indicadores WHO/GHO cargados para cruzar con accidentes por país-año (JOIN semántico, sin FK directa).';
COMMENT ON COLUMN proyecto.indicador_who.valor IS
  'Valor central del indicador. Para SA_0000001688: litros de alcohol puro per cápita/año, población 15+.';
COMMENT ON COLUMN proyecto.indicador_who.valor_ic_inf IS 'Límite inferior del intervalo de confianza (estimado WHO).';
COMMENT ON COLUMN proyecto.indicador_who.valor_ic_sup IS 'Límite superior del intervalo de confianza (estimado WHO).';

COMMIT;
