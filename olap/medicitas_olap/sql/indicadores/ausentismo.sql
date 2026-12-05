-- b) Tasa de ausentismo: ausentes / (atendidas + ausentes), por mes local de atención (Etapa 10, E2-9).
-- Solo cuentan las citas con desenlace. Sin desenlaces el denominador es 0 y NULLIF devuelve NULL ("sin datos"),
-- nunca 0. Parámetros como en estados.sql.
SELECT mes_atencion,
       CASE :desglose WHEN 'profesional' THEN CAST(profesional_id AS STRING)
                      WHEN 'servicio'    THEN CAST(servicio_id AS STRING)
                      ELSE 'total' END                                        AS grupo,
       max(CASE :desglose WHEN 'profesional' THEN profesional_nombre
                          WHEN 'servicio'    THEN servicio_nombre END)        AS grupo_nombre,
       SUM(es_ausente) / NULLIF(SUM(es_atendida) + SUM(es_ausente), 0)        AS valor
FROM ${bi}.v_citas
WHERE clinica_codigo = :clinica_codigo
  AND mes_atencion BETWEEN :desde AND :hasta
GROUP BY 1, 2
ORDER BY 1, 2
