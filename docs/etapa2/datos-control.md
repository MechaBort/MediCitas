# Conjunto de control (Etapa 10)

> **Para qué sirve:** comprobar los indicadores contra números **calculados a mano** (R5), sin usar el código del
> pipeline para obtenerlos. Si el pipeline y la cuenta a mano coinciden, los dos razonamientos llegaron al mismo
> resultado por caminos distintos.
>
> **Dónde está:** los datos, en `olap/datos/control/`; la carga, en `scripts/etapa2/control.sh`; los esperados, en
> `olap/datos/control/esperados.yaml`; las pruebas, en `olap/tests/integracion/test_conciliacion.py` y
> `test_calidad.py`.
>
> **Revisión independiente (R5):** hecha. Emmanuel rehízo las cuentas de la
> sección 4 desde la tabla de la sección 3 y firmó en la [sección 6](#6-revisión-independiente).

## 1. Qué cubre

| Caso | Dónde | Por qué |
|---|---|---|
| Los cinco estados | Las tres clínicas | Cada indicador usa una combinación distinta de estados |
| Dos reprogramaciones con cita nueva (900104→900105 y 900206→900207) y una con cambio de profesional (900303→900304) | CTRL-A, CTRL-B y CTRL-C | La reprogramada es un estado propio y la cita nueva cuenta con su propia creación |
| Borde de mes local: 900201, 23:30 del 31 de enero en Bogotá = 04:30Z del 1 de febrero | CTRL-B | Debe contar en enero (mes local), no en febrero (UTC) |
| Mes vacío | CTRL-C, febrero | "Sin datos": ninguna fila, nunca un 0 |
| Grupo con solo reprogramadas | CTRL-C, marzo, profesional C2 | Denominador nulo en b, c y d |
| Cambio de especialidad el 2025-02-15T12:00Z, con citas creadas antes y después | CTRL-A, profesional A1 | SCD tipo 2 y reasociación tardía de 900111 |
| Duplicado exacto, versión atrasada, estado inválido y `CONFLICTO_VERSION` | `lote-anomalias/` | Cuarentena con motivo y versiones que no revierten (CA5) |
| Cita con un profesional desconocido que llega en un lote posterior | `lote-dimension-tardia/` y `lote-dimension-resuelta/` | Miembro inferido y su resolución (E2-7) |

**Estructura:**

| Clínica | Zona horaria | Profesionales (especialidad) | Servicios |
|---|---|---|---|
| CTRL-A (9001) | America/Costa_Rica, UTC−6 | A1 90001 (Medicina; desde 2025-02-15T12:00Z también Cardiología), A2 90002 (Pediatría) | 9101 Consulta general (A1), 9102 Consulta pediátrica (A1 y A2) |
| CTRL-B (9002) | America/Bogota, UTC−5 | B1 90003 (Medicina), B2 90004 (Cardiología) | 9201 Consulta general (B1), 9202 Electrocardiograma (B2) |
| CTRL-C (9003) | America/Costa_Rica, UTC−6 | C1 90005 (Medicina), C2 90006 (Pediatría) | 9301 Consulta general (C1), 9302 Consulta pediátrica (C2) |

Las especialidades se llaman `Control Medicina`, `Control Pediatría` y `Control Cardiología`, para no mezclarse con
las del seed. Todas las fechas son absolutas, de enero a marzo de 2025; los ids son fijos para que los lotes
armados a mano puedan nombrar citas reales.

## 2. Cómo se carga

`scripts/etapa2/control.sh` reinicia la capa analítica (`python -m medicitas_olap reiniciar --confirmar`: borra `wh`,
`bi`, el crudo, el staging y `ctl`, sin tocar el OLTP), borra las clínicas CTRL-* del OLTP (`limpiar.sql`) y luego:

1. `fase1.sql` y el DAG en modo `inicial`.
2. `fase2.sql` y el DAG en modo `incremental`.
3. Inyecta `lote-anomalias/` y `lote-dimension-tardia/`, y el DAG en modo `incremental`.
4. Inyecta `lote-dimension-resuelta/`, y el DAG en modo `incremental`.

Al final hay 26 citas de control en `bi.v_citas`: 25 del OLTP y la de la dimensión tardía.

## 3. Las citas (estado final)

Anticipación = horas entre la creación y el inicio de la atención, las dos en hora local de la clínica (la zona no
tiene horario de verano, así que la resta local es igual a la resta en UTC). Las reprogramadas no entran en d.

| Cita | Clínica | Mes local | Prof. | Serv. | Atención (local) | Creada (local) | Anticip. (h) | Estado final | Fase |
|---|---|---|---|---|---|---|---|---|---|
| 900101 | A | 2025-01 | 90001 | 9101 | 01-10 09:00 | 01-08 09:00 | 48 | atendida | 1 |
| 900102 | A | 2025-01 | 90001 | 9101 | 01-10 10:00 | 01-09 10:00 | 24 | ausente | 1 |
| 900103 | A | 2025-01 | 90001 | 9102 | 01-15 09:00 | 01-12 09:00 | 72 | cancelada | 1 |
| 900104 | A | 2025-01 | 90002 | 9102 | 01-20 09:00 | 01-18 09:00 | (48) | reprogramada → 900105 | 1 |
| 900105 | A | 2025-01 | 90002 | 9102 | 01-22 09:00 | 01-19 09:00 | 72 | atendida | 1 |
| 900106 | A | 2025-01 | 90002 | 9102 | 01-25 09:00 | 01-24 21:00 | 12 | atendida | 1 |
| 900107 | A | 2025-02 | 90001 | 9101 | 02-10 09:00 | 02-08 09:00 | 48 | atendida | 1 → 2 |
| 900108 | A | 2025-02 | 90002 | 9102 | 02-12 09:00 | 02-11 09:00 | 24 | cancelada | 1 → 2 |
| 900109 | A | 2025-02 | 90001 | 9101 | 02-20 09:00 | 02-14 09:00 | 144 | reservada | 2 |
| 900110 | A | 2025-02 | 90001 | 9101 | 02-20 10:00 | 02-16 10:00 | 96 | atendida | 2 |
| 900111 | A | 2025-03 | 90001 | 9101 | 03-05 09:00 | 03-01 09:00 | 96 | ausente | 1 |
| 900112 | A | 2025-03 | 90002 | 9102 | 03-05 09:00 | 03-04 09:00 | 24 | reservada | 1 |
| 900150 | A | 2025-03 | 90099 | 9101 | 03-20 09:00 | 03-18 09:00 | 48 | atendida | 3 (dimensión tardía) |
| 900201 | B | 2025-01 | 90003 | 9201 | 01-31 23:30 | 01-30 23:30 | 24 | atendida | 1 |
| 900202 | B | 2025-01 | 90004 | 9202 | 01-14 08:00 | 01-10 08:00 | 96 | ausente | 1 |
| 900203 | B | 2025-01 | 90004 | 9202 | 01-14 09:00 | 01-13 21:00 | 12 | atendida | 1 |
| 900204 | B | 2025-02 | 90003 | 9201 | 02-01 08:00 | 01-31 08:00 | 24 | ausente | 1 → 2 |
| 900205 | B | 2025-02 | 90003 | 9201 | 02-03 08:00 | 01-30 08:00 | 96 | cancelada | 1 |
| 900206 | B | 2025-02 | 90004 | 9202 | 02-05 08:00 | 02-03 08:00 | (48) | reprogramada → 900207 | 1 |
| 900207 | B | 2025-02 | 90004 | 9202 | 02-06 08:00 | 02-04 08:00 | 48 | atendida | 1 → 2 |
| 900208 | B | 2025-03 | 90003 | 9201 | 03-10 08:00 | 03-09 08:00 | 24 | atendida | 1 |
| 900209 | B | 2025-03 | 90003 | 9201 | 03-12 08:00 | 03-10 08:00 | 48 | cancelada | 2 |
| 900301 | C | 2025-01 | 90005 | 9301 | 01-08 09:00 | 01-07 09:00 | 24 | atendida | 1 |
| 900302 | C | 2025-01 | 90006 | 9302 | 01-08 10:00 | 01-05 10:00 | 72 | atendida | 1 |
| 900303 | C | 2025-03 | 90006 | 9302 | 03-03 09:00 | 03-01 09:00 | (48) | reprogramada → 900304 | 1 |
| 900304 | C | 2025-03 | 90005 | 9301 | 03-04 09:00 | 03-02 09:00 | 48 | atendida | 1 |

"1 → 2": la cita llega reservada en la fase 1 y la fase 2 le pone el desenlace o la cancela.

## 4. Las cuentas

Fórmulas (detalle en [`indicadores.md`](indicadores.md)):

- **a)** citas por estado.
- **b) ausentismo** = ausentes / (atendidas + ausentes).
- **c) cancelación** = canceladas / (reservadas + atendidas + ausentes + canceladas).
- **d) anticipación** = promedio de la anticipación de las citas que no son reprogramadas.

Un denominador 0 da "sin datos" (null).

### CTRL-A

| Mes | Grupo | Citas | a) estados | b) | c) | d) |
|---|---|---|---|---|---|---|
| 2025-01 | total | 101–106 | at 3 (101, 105, 106), au 1, ca 1, rep 1 | 1/(3+1) = 1/4 | 1/(0+3+1+1) = 1/5 | (48+24+72+72+12)/5 = 228/5 = 45,6 |
| 2025-01 | A1 90001 | 101, 102, 103 | at 1, au 1, ca 1 | 1/2 | 1/3 | (48+24+72)/3 = 48 |
| 2025-01 | A2 90002 | 104, 105, 106 | at 2, rep 1 | 0/2 = 0 | 0/2 = 0 | (72+12)/2 = 42 |
| 2025-01 | serv. 9101 | 101, 102 | at 1, au 1 | 1/2 | 0/2 = 0 | (48+24)/2 = 36 |
| 2025-01 | serv. 9102 | 103–106 | at 2, ca 1, rep 1 | 0/2 = 0 | 1/3 | (72+72+12)/3 = 52 |
| 2025-02 | total | 107–110 | at 2, ca 1, res 1 | 0/2 = 0 | 1/(1+2+0+1) = 1/4 | (48+24+144+96)/4 = 78 |
| 2025-02 | A1 = serv. 9101 | 107, 109, 110 | at 2, res 1 | 0/2 = 0 | 0/3 = 0 | (48+144+96)/3 = 96 |
| 2025-02 | A2 = serv. 9102 | 108 | ca 1 | 0/0: null | 1/1 = 1 | 24 |
| 2025-03 | total | 111, 112, 150 | at 1, au 1, res 1 | 1/2 | 0/3 = 0 | (96+24+48)/3 = 56 |
| 2025-03 | A1 90001 | 111 | au 1 | 1/1 = 1 | 0/1 = 0 | 96 |
| 2025-03 | A2 = serv. 9102 | 112 | res 1 | 0/0: null | 0/1 = 0 | 24 |
| 2025-03 | 90099 | 150 | at 1 | 0/1 = 0 | 0/1 = 0 | 48 |
| 2025-03 | serv. 9101 | 111, 150 | at 1, au 1 | 1/2 | 0/2 = 0 | (96+48)/2 = 72 |

### CTRL-B

Los servicios coinciden con los profesionales (9201 = B1 y 9202 = B2).

| Mes | Grupo | Citas | a) estados | b) | c) | d) |
|---|---|---|---|---|---|---|
| 2025-01 | total | 201, 202, 203 | at 2, au 1 | 1/3 | 0/3 = 0 | (24+96+12)/3 = 44 |
| 2025-01 | B1 90003 | 201 | at 1 | 0/1 = 0 | 0 | 24 |
| 2025-01 | B2 90004 | 202, 203 | at 1, au 1 | 1/2 | 0 | (96+12)/2 = 54 |
| 2025-02 | total | 204–207 | at 1, au 1, ca 1, rep 1 | 1/2 | 1/(0+1+1+1) = 1/3 | (24+96+48)/3 = 56 |
| 2025-02 | B1 90003 | 204, 205 | au 1, ca 1 | 1/1 = 1 | 1/2 | (24+96)/2 = 60 |
| 2025-02 | B2 90004 | 206, 207 | at 1, rep 1 | 0/1 = 0 | 0/1 = 0 | 48 |
| 2025-03 | total = B1 | 208, 209 | at 1, ca 1 | 0/1 = 0 | 1/2 | (24+48)/2 = 36 |

B2 no tiene citas en marzo: no aparece.

### CTRL-C

Los servicios coinciden con los profesionales (9301 = C1 y 9302 = C2).

| Mes | Grupo | Citas | a) estados | b) | c) | d) |
|---|---|---|---|---|---|---|
| 2025-01 | total | 301, 302 | at 2 | 0/2 = 0 | 0/2 = 0 | (24+72)/2 = 48 |
| 2025-01 | C1 90005 | 301 | at 1 | 0 | 0 | 24 |
| 2025-01 | C2 90006 | 302 | at 1 | 0 | 0 | 72 |
| 2025-02 | — | ninguna | sin filas | sin datos | sin datos | sin datos |
| 2025-03 | total | 303, 304 | at 1, rep 1 | 0/1 = 0 | 0/1 = 0 | 48 |
| 2025-03 | C1 90005 | 304 | at 1 | 0 | 0 | 48 |
| 2025-03 | C2 90006 | 303 | rep 1 | 0/0: null | 0/0: null | sin citas que no sean reprogramadas: null |

## 5. Comprobaciones puntuales

- **Borde de mes:** 900201 tiene `mes_atencion = 2025-01`.
- **SCD2:** `especialidades_al_crear` de 900107 y 900109 (creadas antes del 2025-02-15T12:00Z) es `Control
  Medicina`; la de 900110 y 900111 es `Control Cardiología, Control Medicina`. 900111 se cargó en la fase 1, cuando
  solo existía la primera versión, y la fase 2 la reasocia.
- **Anomalías** (`lote-anomalias/README.md`):
  - 900199 está en cuarentena con `ESTADO_INVALIDO`;
  - 900109 tiene una fila `CONFLICTO_VERSION` (la entrante o la publicada, según cuál tenga el hash menor);
  - 900101 sigue atendida en la versión 2, aunque después llegó su versión 1;
  - el duplicado de 900112 no cambia nada.
- **Dimensión tardía:** 900150 aparece con el profesional 90099, Gabriela Control Tardía, que ya no es inferido.

## 6. Revisión independiente

| Revisó | Fecha | Resultado |
|---|---|---|
| Emmanuel Blanco Alfaro | 6/12/2026 | Excelente |
