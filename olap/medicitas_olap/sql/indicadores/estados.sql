-- a) Citas por estado y mes local de atención, con desglose opcional (Etapa 10, E2-9).
-- Parámetros: :clinica_codigo, :desde y :hasta (YYYY-MM, inclusivos) y :desglose (profesional, servicio o ninguno).
-- reprogramada es un estado propio: la cita original queda reprogramada y la nueva cuenta con su propio estado.
-- El grupo es el id (profesional_id o servicio_id) y su nombre ACTUAL; con desglose ninguno, 'total'.
SELECT mes_atencion,
       CASE :desglose WHEN 'profesional' THEN CAST(profesional_id AS STRING)
                      WHEN 'servicio'    THEN CAST(servicio_id AS STRING)
                      ELSE 'total' END                                        AS grupo,
       max(CASE :desglose WHEN 'profesional' THEN profesional_nombre
                          WHEN 'servicio'    THEN servicio_nombre END)        AS grupo_nombre,
       estado,
       count(*)                                                               AS citas
FROM ${bi}.v_citas
WHERE clinica_codigo = :clinica_codigo
  AND mes_atencion BETWEEN :desde AND :hasta
GROUP BY 1, 2, 4
ORDER BY 1, 2, 4
