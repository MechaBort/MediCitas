-- d) Anticipación promedio de la reserva: horas entre la creación de la cita y su atención, por mes local de
-- atención (Etapa 10, E2-9). Sin las reprogramadas: la cita nueva de una reprogramación cuenta con su propia
-- creación. AVG ignora los NULL del CASE, así que un grupo con solo reprogramadas da NULL ("sin datos").
-- Parámetros como en estados.sql.
SELECT mes_atencion,
       CASE :desglose WHEN 'profesional' THEN CAST(profesional_id AS STRING)
                      WHEN 'servicio'    THEN CAST(servicio_id AS STRING)
                      ELSE 'total' END                                        AS grupo,
       max(CASE :desglose WHEN 'profesional' THEN profesional_nombre
                          WHEN 'servicio'    THEN servicio_nombre END)        AS grupo_nombre,
       AVG(CASE WHEN es_reprogramada = 0 THEN anticipacion_horas END)         AS valor
FROM ${bi}.v_citas
WHERE clinica_codigo = :clinica_codigo
  AND mes_atencion BETWEEN :desde AND :hasta
GROUP BY 1, 2
ORDER BY 1, 2
