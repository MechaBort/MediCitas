-- c) Tasa de cancelación: canceladas / (reservadas + atendidas + ausentes + canceladas), por mes local de atención
-- (Etapa 10, E2-9). La reprogramada no entra en el denominador: no se canceló, se movió, y la cita nueva ya cuenta.
-- Un grupo con solo reprogramadas da NULL ("sin datos"). Parámetros como en estados.sql.
SELECT mes_atencion,
       CASE :desglose WHEN 'profesional' THEN CAST(profesional_id AS STRING)
                      WHEN 'servicio'    THEN CAST(servicio_id AS STRING)
                      ELSE 'total' END                                        AS grupo,
       max(CASE :desglose WHEN 'profesional' THEN profesional_nombre
                          WHEN 'servicio'    THEN servicio_nombre END)        AS grupo_nombre,
       SUM(es_cancelada)
         / NULLIF(SUM(es_reservada) + SUM(es_atendida) + SUM(es_ausente) + SUM(es_cancelada), 0) AS valor
FROM ${bi}.v_citas
WHERE clinica_codigo = :clinica_codigo
  AND mes_atencion BETWEEN :desde AND :hasta
GROUP BY 1, 2
ORDER BY 1, 2
