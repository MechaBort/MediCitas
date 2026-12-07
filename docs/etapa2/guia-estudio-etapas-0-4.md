# Guía de estudio: lo construido en las etapas 0 a 4

Esta guía explica con palabras sencillas qué se hizo en la primera parte de la Etapa 2 y por qué se hizo así. No hace
falta leer código para seguirla. Cuando algo tenga un archivo detrás, lo menciono para que puedas ir a verlo después.

## Para qué sirve todo esto

En la Etapa 1 construimos el sistema que usan las clínicas día a día: reservar citas, cancelarlas, marcar si el
paciente llegó. Esa base de datos (el OLTP) está pensada para muchas operaciones pequeñas y rápidas. El problema
aparece cuando un administrador quiere responder preguntas sobre el pasado, por ejemplo cuántas citas se cancelaron en
marzo o qué profesional tiene más ausencias. Si esas consultas se hicieran directamente sobre el OLTP, competirían con
las reservas por los mismos recursos, y además los datos cambiarían mientras se arma el reporte.

La solución del enunciado es copiar los datos, por lotes, a otro lugar pensado para el análisis (el warehouse), y
consultar ahí. Copiar suena fácil, pero tiene una trampa: si copias de más, los indicadores cuentan citas dos veces; si
copias de menos, desaparecen citas sin que nadie lo note. Casi todo lo que hicimos hasta ahora existe para evitar esas
dos cosas.

## El recorrido completo, y dónde vamos

El camino que seguirá una cita es este:

```
OLTP (PostgreSQL) → extracción por lotes → archivos crudos → transformación con Spark → warehouse (Parquet) → Superset
```

Las etapas 0 a 4 cubren la primera mitad: dejar listas las herramientas y sacar los datos del OLTP de forma segura
hasta los archivos crudos. La transformación, el warehouse y los tableros vienen después.

## Etapa 1: las piezas del sistema

Agregamos varios servicios nuevos al mismo `docker compose up` de la Etapa 1. Conviene pensar en cada uno por lo que
hace, más que por su nombre:

- Spark es el motor que procesa los datos. Corre dentro del contenedor de Airflow cuando hay que extraer o transformar.
- Los datos analíticos se guardan como archivos Parquet en un volumen compartido (`/data/medicitas`). Parquet es un
  formato por columnas, muy rápido para contar y sumar.
- Hive Metastore es el catálogo. Los archivos por sí solos no tienen nombre de tabla; el metastore guarda que la tabla
  `wh.fact_cita` vive en tal carpeta y tiene tales columnas. Es como el índice de una biblioteca: los libros están en
  los estantes, y el índice dice dónde está cada uno.
- Spark Thrift Server es la ventanilla por donde se hacen consultas SQL al warehouse. Superset se conecta ahí.
- Airflow es el que organiza el trabajo: decide qué tarea corre primero, reintenta si algo falla y registra cada
  corrida. Su DAG llega en la Etapa 9.
- Superset es donde se verán los indicadores.

Un detalle importante: todos los contenedores ven el volumen en la misma ruta. Si un job guarda en el catálogo que una
tabla está en `file:/data/medicitas/warehouse/wh.db/humo`, el Thrift Server tiene que encontrar exactamente esa carpeta.
Si cada contenedor usara una ruta distinta, el catálogo apuntaría a lugares que no existen para quien consulta.

También separamos los servicios en tres redes. Superset solo puede hablar con el Thrift Server y con su propia base;
ni siquiera puede encontrar el PostgreSQL de las citas. Lo probamos: desde Superset, el nombre `db` no se resuelve. Así,
aunque alguien lograra meterse en Superset, no tendría camino hacia los datos de los pacientes.

La prueba de humo (`scripts/etapa2/humo.sh`) confirma que las piezas funcionan juntas: un job escribe tres filas, el
metastore las registra, una sesión nueva del Thrift Server las cuenta, y después de reiniciar los servicios las filas
siguen ahí. Elegimos Hive 3.1.3 y no la versión 4 porque Spark 3.5 usa llamadas que Hive 4 eliminó; con la versión 4 se
verían las bases, pero las consultas fallarían.

## Etapa 2: cómo saber qué cambió

Para copiar por lotes hay que responder una pregunta en cada corrida: ¿qué citas son nuevas o cambiaron desde la última
vez? La respuesta obvia sería usar la columna `updated_at`, pero falla en un caso concreto. PostgreSQL llena
`updated_at` con la hora en que empezó la transacción, no con la hora en que se guardó. Mira este ejemplo:

| Hora | Recepcionista | Extracción |
|---|---|---|
| 10:00:00 | Empieza a cancelar la cita 7. `updated_at` queda en 10:00:00 | |
| 10:00:05 | | Copia todo lo cambiado hasta las 10:00:05 y anota "ya copié hasta las 10:00:05" |
| 10:00:06 | Termina de guardar la cancelación | |
| 10:05:00 | | Busca cambios después de las 10:00:05. La cita 7 dice 10:00:00, así que no aparece |

La cancelación de la cita 7 se pierde para siempre, y ningún error lo avisa. Por eso agregamos dos columnas a las
citas, y las llena un trigger cada vez que alguien crea o modifica una cita:

- `version` cuenta los cambios de una cita en particular. Una cita recién creada tiene versión 1; si después se
  cancela, pasa a versión 2.
- `change_seq` es un número global que nunca se repite. Cada cambio de cualquier cita recibe el siguiente número.

Sirven para cosas distintas. `change_seq` responde qué cambió desde la última copia: basta pedir los números mayores al
último que copiamos. `version` resuelve otro problema que veremos en la Etapa 6: si por alguna razón llega una copia
vieja de una cita (versión 1) después de una más nueva (versión 2), nos quedamos con la 2 y la vieja no deshace el
cambio.

Falta un detalle. Los números también se asignan al empezar el cambio, así que el mismo problema de la tabla podría
ocurrir con `change_seq`. Para eso está la función `olap.registrar_corte()`. Antes de copiar, la función pide un
bloqueo sobre la tabla de citas que obliga a esperar a todos los que estaban guardando algo en ese momento. Cuando el
bloqueo se concede, ya nadie está a medio guardar, y el número más alto que existe marca un corte seguro: todo lo que
está por debajo ya quedó guardado. El bloqueo se suelta enseguida, así que las reservas solo esperan unos
milisegundos. Es parecido a cerrar la puerta de una tienda un instante para contar a la gente que ya está adentro,
y volver a abrirla. Si alguien tarda más de 5 segundos en terminar, el corte se cancela y se intenta de nuevo más
tarde, para no dejar las reservas esperando.

Por último, creamos una cuenta especial para la extracción, `mc_olap_extract`. Esa cuenta no puede leer ninguna tabla
del sistema. Solo ve cuatro vistas del esquema `olap` (citas, clínicas, profesionales y servicios) que no incluyen
nada del paciente, ni el motivo de la consulta, ni el motivo de cancelación. Aunque el código de la capa analítica
tuviera un error, no podría copiar datos personales, porque nunca tiene acceso a ellos.

Todo esto está en `db/sql/06-etapa2-olap.sql` y explicado con más detalle en `docs/etapa2/cambios-oltp.md`.

## Etapa 3: el cuaderno de control

El proceso necesita recordar por dónde va. Eso vive en una base pequeña aparte, el esquema `ctl`, y funciona como el
marcador de un libro. La tabla `checkpoint` dice hasta qué `change_seq` ya copiamos, y la tabla `lote` registra cada
copia con su estado: en proceso (EXTRAYENDO), lista (LISTO) o descartada (DESCARTADO).

La regla más importante es que el marcador solo se mueve cuando la copia está completa y revisada, y que mover el
marcador y marcar el lote como listo ocurren juntos, en una sola transacción. Imagina que el proceso marca el lote
como listo y se apaga la máquina antes de mover el marcador. Si fueran dos pasos separados, quedaría un lote listo con
el marcador atrasado, o al revés. Como es una sola transacción, o pasan las dos cosas o no pasa ninguna. Hay una prueba
que provoca justo ese apagón y comprueba que no queda nada a medias.

Otra regla: cada lote tiene que empezar exactamente donde terminó el anterior. Si el último lote llegó hasta el 4046,
el siguiente empieza en 4046. Así no pueden quedar huecos entre dos copias.

También hay un candado para que dos corridas del proceso no trabajen al mismo tiempo, porque se pisarían. El candado
es de PostgreSQL y pertenece a la conexión: si el proceso muere, PostgreSQL cierra su conexión y suelta el candado
solo. Con un archivo de bloqueo en disco pasaría lo contrario, quedaría ahí aunque el proceso hubiera muerto y nadie
podría volver a correr el ETL hasta borrarlo a mano.

Esta etapa también dejó lista la forma de probar todo: cada prueba declara qué requisito del enunciado cubre (por
ejemplo `E2-2` o `CA4`), y `scripts/etapa2/pruebas.sh` arma con eso la matriz de trazabilidad en
`docs/etapa2/matriz-trazabilidad.md`.

## Etapa 4: un lote de principio a fin

Con todo lo anterior, ya se puede copiar. Así fue la carga inicial real:

```
extraccion: lote 1 (inicial) ventana (0, 4046] filas {'citas': 4030, 'clinicas': 3, 'profesionales': 11, 'servicios': 12}
extraccion: lote 1 validado; checkpoint en 4046
```

Lo que pasó por dentro, en orden:

1. Se registró el lote 1 en estado EXTRAYENDO.
2. Se tomó el corte: el número más alto confirmado era 4046.
3. Spark leyó las citas con `change_seq` mayor que 0 y hasta 4046, y además las tablas completas de clínicas,
   profesionales y servicios, que son pequeñas.
4. Todo se escribió primero en una carpeta temporal (`raw/_tmp/`), y al terminar se renombró a `raw/lote000001/`.
   Renombrar una carpeta es instantáneo, así que el lote aparece completo o no aparece.
5. Se escribió `_MANIFIESTO.json`, un resumen con cuántas filas tiene cada archivo y una huella SHA-256 de cada uno.
   La huella cambia si se altera un solo carácter del archivo.
6. Se revisó el lote contra su manifiesto. Como todo coincidía, el lote pasó a LISTO y el marcador avanzó a 4046.

Fueron 4030 citas y no 4046 porque algunos números se gastaron en cambios que después se deshicieron, o en citas que
volvieron a cambiar y recibieron un número más alto. Que haya huecos en la numeración no importa; lo que importa es el
orden. Así se ve una cita en el archivo crudo:

```json
{"clinica_id": 1, "cita_id": 146, "profesional_id": 6, "servicio_id": 2, "estado": "atendida",
 "atencion_inicio": "2026-10-07T21:00:00.000000Z", "creada_en": "2026-10-03T21:00:00.000000Z",
 "cancelada_en": null, "version": 1, "change_seq": 1}
```

Las horas están en UTC y con microsegundos. No hay ningún dato del paciente.

La parte interesante es qué pasa cuando algo sale mal, porque el enunciado lo pregunta explícitamente:

- Si el proceso se cae mientras escribe, lo escrito queda solo en la carpeta temporal y nadie lo lee. La siguiente
  corrida descarta ese lote, borra lo temporal y vuelve a pedir la misma ventana.
- Si se cae después de renombrar pero antes de escribir el manifiesto, la carpeta existe pero sin resumen. La revisión
  la rechaza, porque una carpeta sin manifiesto no cuenta como lote.
- Si alguien modifica un archivo después de escrito, la huella ya no coincide, el lote se descarta y el marcador no se
  mueve.
- Si una cita cambia justo entre el corte y la lectura de Spark, su nuevo número es mayor que el corte. No entra en este
  lote y entra completa en el siguiente. Hay una prueba que provoca ese cambio en el momento exacto.

En ningún caso el marcador avanza sobre algo incompleto. Puede pasar que una ventana se lea dos veces después de una
caída, y eso está bien, porque la `version` resolverá los repetidos más adelante. Lo que nunca pasa es que un cambio
desaparezca sin dejar rastro.

## La pregunta de la defensa

El enunciado dice que la defensa retomará esta pregunta: "Si un registro se procesa dos veces o una ejecución falla y
se repite, ¿los indicadores siguen siendo correctos?". Con lo construido ya podemos responder la mitad que corresponde
a la extracción. No se pierden cambios, porque el corte espera a los que están guardando y el marcador solo avanza
sobre lotes revisados. Los cambios repetidos pueden llegar, pero cada uno trae su `version`, que es justo lo que la
transformación usará para quedarse con el más nuevo. La otra mitad, que repetir un lote no duplique citas en el
warehouse, se construye en las etapas 6 y 8.

## Lo que falta

En la Etapa 5 se define el warehouse: una tabla central de citas (los hechos) rodeada de tablas descriptivas de
clínicas, profesionales, servicios y fechas (las dimensiones). La Etapa 6 transforma los lotes crudos en esas tablas,
manda a cuarentena los registros con errores y resuelve las versiones. La 7 guarda la historia de las especialidades de
cada profesional. La 8 publica los datos sin que nadie vea resultados a medias. Después vienen el DAG de Airflow, los
cuatro indicadores, Superset, la medición de rendimiento, las pruebas finales y la documentación.

## Para comprobar que lo entendiste

Intenta responder sin mirar. Si puedes, tienes la idea general:

1. ¿Por qué `updated_at` no sirve para saber qué cambió? Explícalo con un ejemplo.
2. ¿En qué se diferencian `version` y `change_seq`, y para qué se usa cada una?
3. ¿Qué hace `registrar_corte()` y por qué las reservas solo esperan milisegundos?
4. ¿Por qué el marcador y el estado del lote se actualizan en la misma transacción?
5. Si el proceso se cae antes de escribir el manifiesto, ¿qué queda en disco y qué hace la siguiente corrida?
6. Una cita se cancela justo después del corte. ¿En qué lote aparece y con qué versión?
7. ¿Por qué Superset no puede llegar a los datos de los pacientes, aunque alguien lo intentara?
