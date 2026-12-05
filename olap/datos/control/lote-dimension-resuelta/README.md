# Lote que resuelve la dimensión tardía (fase 4 del conjunto de control)

Trae al profesional 90099 (Gabriela Control Tardía, CTRL-A). Después de aplicarlo, `dim_profesional` ya no lo tiene
como miembro inferido y `bi.v_citas` muestra su nombre en la cita 900150.

`citas.jsonl` va vacío a propósito: `inyectar` exige ese archivo en todo lote (un lote sin citas es válido, pero
sin el archivo sería un error de armado).
