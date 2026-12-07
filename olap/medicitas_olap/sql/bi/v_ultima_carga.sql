-- Última carga publicada, repetida por clínica (Etapa 8). Tiene clinica_codigo para que la regla RLS de cada clínica
-- en Superset también la filtre. Vacía hasta la primera publicación.
SELECT
    c.codigo        AS clinica_codigo,
    c.nombre        AS clinica_nombre,
    m.publicacion_id,
    m.lotes,
    m.corte_hasta_seq,
    m.corte_en,
    m.completada_en
FROM ${wh}.dim_clinica c
CROSS JOIN (SELECT * FROM ${wh}.meta_carga ORDER BY publicacion_id DESC LIMIT 1) m
WHERE NOT c.es_inferido
