-- Calidad de datos (Etapa 8): registros en cuarentena por clínica, entidad, motivo y lote. Solo para administración.
-- clinica_codigo es nulo si el registro no traía una clínica legible.
SELECT
    c.codigo              AS clinica_codigo,
    q.entidad,
    q.motivo,
    q.clase,
    q.lote,
    count(*)              AS registros,
    max(q.detectado_en)   AS ultimo_detectado_en
FROM ${wh}.cuarentena q
LEFT JOIN ${wh}.dim_clinica c ON c.clinica_id = q.clinica_id
GROUP BY c.codigo, q.entidad, q.motivo, q.clase, q.lote
