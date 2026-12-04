# Contrato de la API

Todas las rutas, salvo `/health`, exigen `Authorization: Bearer <token>`. Los cuerpos son JSON. Un error
siempre responde `{ "error": "mensaje" }`; si es de validación (400), también trae
`"details": [{ "field": "...", "problem": "..." }]`. Un campo que la ruta no espera se rechaza con 400 (por
ejemplo, mandar `clinicId`: la clínica siempre sale del token).

Códigos comunes a todas las rutas protegidas: 401 sin token válido, 403 sin el permiso, 400 si el body o los
parámetros no son válidos o el JSON está mal formado.

Cualquier ruta puede responder **503** `{"error":"La base de datos no está disponible por un momento; reintente en
unos segundos"}` si la conexión con la base se cayó o la base está arrancando, apagándose o cambiando de principal
(el failover de Kubernetes). La API no reintenta por su cuenta: si la conexión se cayó durante el COMMIT, no sabe si la
operación quedó guardada. Por eso, ante un 503 en una escritura (una reserva, por ejemplo), conviene consultar antes de
repetirla.

- **Colección de peticiones versionada (§5 del enunciado):** `requests/medicitas.http`, en el formato de REST Client
  (VS Code). Cubre todas las rutas (RF1–RF21 y el §9) como un recorrido que se corre en orden sobre una base recién
  creada: tokens de Keycloak, catálogos, horario, el ciclo completo de una cita (disponibilidad → reserva →
  reprogramación → cancelación → desenlace → nota clínica), pacientes, agenda, reportes, bitácora y los casos de
  rechazo `400`, `401`, `403`, `404` y `409`. Las instrucciones y las dos variables que hay que ajustar (`@dia` y
  `@citaPasadaId`) están al inicio del archivo.
  - **Desde la terminal, sin instalar nada:** `node tests/tools/correr-coleccion.mjs citaPasadaId=<id> hoy=<día>`
    ejecuta todas las peticiones en orden y compara cada respuesta con el código que anuncia su título.

### Errores de las reglas de negocio
Varias reglas las garantiza la base de datos. Cuando una operación las viola, la API responde así
(`packages/common/src/errors.js`):

| Situación | Error de la base | Código |
|---|---|---|
| El profesional ya tiene una cita reservada en ese horario: espacio ya tomado (I1) | `23P01` en `ex_appointments_professional` | 409 |
| El paciente ya tiene una cita reservada en ese horario, con cualquier profesional (I2) | `23P01` en `ex_appointments_patient` | 409 |
| Dos bloques de horario del mismo profesional se cruzan (RF5) | `23P01` en `ex_schedules_overlap` | 409 |
| La cita cae fuera del horario del profesional o dentro de un bloqueo (I3) | `MC001` | 400 |
| La cita ya está en un estado final y no admite cambios (RF13) | `MC002` | 409 |
| Se registra el desenlace antes de la hora de inicio (RF12) | `MC003` | 409 |
| Se borra o recorta un bloque de horario que tiene citas reservadas (I3) | `MC006` | 409 |
| Mover una cita o modificar la bitácora (I4, I6) | `42501` | 403: los permisos de la base lo frenan antes del trigger (`MC004`, `MC005`), que solo respondería 500 si los permisos estuvieran mal configurados |

En Windows con Git Bash, `curl -d '...'` no envía en UTF-8 los caracteres como tildes o ñ. Para probar con
esos datos, guarde el body en un archivo y use `curl --data-binary @body.json`.

### `GET /health`
Sin token. `200 {"status":"ok","db":"up"}` o `503` si la base no responde.

### `GET /me`
Cualquier usuario registrado. `200 {"userId", "clinicId", "role", "permissions": [...]}`.

### `POST /clinics` (RF1)
Permiso `clinics.create` (administrador de plataforma). Crea la clínica y su primer administrador.
```json
{
  "clinicCode": "heredia",
  "clinicName": "Clínica Heredia",
  "timeZone": "America/Costa_Rica",
  "admin": {
    "username": "admin.heredia",
    "email": "admin.heredia@example.com",
    "name": "Ana",
    "lastName": "Vargas",
    "password": "contraseña-inicial",
    "temporaryPassword": true
  }
}
```
- `timeZone`: nombre IANA, validado contra `pg_timezone_names`.
- `username`: 3 a 50 caracteres, minúsculas, números, `.`, `-` o `_`. `password`: mínimo 8 caracteres.
- `temporaryPassword` (por defecto `true`): Keycloak obliga a cambiarla en el primer inicio de sesión, que
  se hace desde `http://localhost:8080/realms/medicitas/account`. Mientras no la cambie, pedir un token con
  `curl` falla. Con `false` se puede usar de inmediato.

| Código | Caso |
|---|---|
| 201 | Creada. Devuelve la clínica y `admin: {userId, username, name, lastName, role}` |
| 400 | Body inválido o zona horaria desconocida |
| 409 | Ya existe una clínica con ese código, o un usuario con ese `username` o `email` |

### `GET /users` y `GET /users/{userId}` (RF2)
Permiso `users.manage` (administrador de clínica). Lista los usuarios de la clínica del token, o uno solo.
Cada usuario: `{userId, name, lastName, role, isActive, createdAt, updatedAt}`.
Un usuario de otra clínica responde 404, igual que uno que no existe.

### `POST /users` (RF2)
Permiso `users.manage`. Mismos campos que `admin` en `POST /clinics`, más `"role"`: `"clinic_admin"` o
`"reception"`. Los profesionales se dan de alta por su propia ruta (RF4), porque además llevan licencia,
especialidades y servicios.

| Código | Caso |
|---|---|
| 201 | Creado, en la clínica de quien lo crea. Devuelve el usuario y su `username` |
| 400 | Body inválido o rol no permitido |
| 409 | Ya existe un usuario con ese `username` o `email` |

### `PATCH /users/{userId}` (RF2)
Permiso `users.manage`. Body con uno o ambos campos: `{"role": "clinic_admin" | "reception", "isActive": false}`.
`isActive: false` es la baja lógica y `true` la reactivación.

| Código | Caso |
|---|---|
| 200 | Aplicado en la base y en Keycloak. Devuelve el usuario |
| 400 | Body vacío o inválido |
| 404 | El usuario no existe en la clínica del token |
| 409 | Es el propio usuario (no puede quitarse el rol ni darse de baja), o es un profesional y se pidió cambiar su rol |
| 502 | Se guardó en la base pero no en Keycloak; el usuario queda sin acceso hasta repetir la petición |

### Catálogo de servicios (`RF3`)
Permiso `services.manage` (administrador de clínica). Cada servicio pertenece a la clínica del token, tiene una
duración en minutos mayor que cero (que decide el fin de cada cita reservada, I4) y requiere una especialidad del
catálogo global.

#### `GET /services/specialties`
Devuelve el catálogo global de especialidades médicas: `[{specialtyId, specialtyName}]`.

#### `GET /services` y `GET /services/{serviceId}`
Lista los servicios de la clínica del token, o devuelve uno solo. Cada servicio:
`{serviceId, serviceName, durationMinutes, specialtyId, specialtyName, isActive, createdAt, updatedAt}`.
Un servicio de otra clínica responde 404, igual que uno que no existe (I5).

#### `POST /services` (RF3)
```json
{
  "serviceName": "Consulta cardiológica",
  "durationMinutes": 40,
  "specialtyId": 1
}
```
| Código | Caso |
|---|---|
| 201 | Creado en la clínica del token. Devuelve el servicio y el header `Location` |
| 400 | Body inválido o `durationMinutes` no positivo |
| 404 | La especialidad indicada no existe |

#### `PATCH /services/{serviceId}` (RF3)
Body con al menos uno de `{serviceName, durationMinutes, specialtyId, isActive}`. Cambiar `durationMinutes` aplica a
las citas nuevas; las ya reservadas conservan su periodo original (I4).

| Código | Caso |
|---|---|
| 200 | Actualizado. Devuelve el servicio |
| 400 | Body vacío o inválido |
| 404 | El servicio no existe en la clínica del token (I5), o la especialidad indicada no existe |

### Profesionales y servicios habilitados (`RF4`)
Permiso `professionals.manage` (administrador de clínica). Un profesional es un usuario con rol `professional` en
Keycloak y en `users`, más su fila 1:1 en `professionals` (`licenseNumber`), sus especialidades
(`specialties_per_professionals`), sus servicios habilitados (`services_per_professionals`) y sus contactos
(`professional_contacts`).

#### `GET /professionals` y `GET /professionals/{professionalId}`
Lista los profesionales de la clínica del token, o devuelve uno solo:
`{professionalId, userId, name, lastName, role: "professional", licenseNumber, isActive, specialties: [{specialtyId, specialtyName}], services: [{serviceId, serviceName, durationMinutes, specialtyId}], contacts: [{contactId, type, value}], createdAt, updatedAt}`.

#### `POST /professionals` (RF4)
Mismos campos de cuenta que `POST /users`, más `licenseNumber`, `specialtyIds` (al menos una), `serviceIds` (opcional,
servicios activos de la clínica cuya especialidad tenga el profesional) y `phone` (opcional):
```json
{
  "username": "carlos.mena",
  "email": "carlos.mena@example.com",
  "name": "Carlos",
  "lastName": "Mena",
  "password": "contraseña-inicial",
  "temporaryPassword": true,
  "licenseNumber": "MED-20400",
  "specialtyIds": [1],
  "serviceIds": [1],
  "phone": "+506 8888 1111"
}
```
| Código | Caso |
|---|---|
| 201 | Creado en Keycloak y en la clínica del token. Devuelve el profesional, su `username` y el header `Location` |
| 400 | Body inválido, o el profesional no tiene la especialidad que requiere alguno de los servicios indicados |
| 404 | Alguna especialidad no existe, o algún servicio no existe, está inactivo o pertenece a otra clínica (I5) |
| 409 | Ya existe un usuario con ese `username` o `email` |

#### `PATCH /professionals/{professionalId}` y `PUT /professionals/{professionalId}/services` (RF4)
- `PATCH /professionals/{professionalId}` recibe al menos uno de `{licenseNumber, specialtyIds, serviceIds, isActive}`.
  Si cambia `isActive`, también actualiza `users` y habilita o deshabilita la cuenta en Keycloak.
- `PUT /professionals/{professionalId}/services` recibe `{"serviceIds": [1, 2]}` y reemplaza la lista de servicios que
  el profesional está habilitado para atender.
- Quitar un servicio o especialidad usa baja lógica (`is_active = false`) sobre la tabla puente para no romper las
  llaves foráneas de citas históricas.

| Código | Caso |
|---|---|
| 200 | Actualizado. Devuelve el profesional |
| 400 | Body vacío o inválido, o el profesional no tiene la especialidad que requiere alguno de los servicios |
| 404 | El profesional, alguna especialidad o algún servicio no existe o pertenece a otra clínica (I5) |
| 502 | El cambio de `isActive` se guardó en la base pero no en Keycloak; repetir la petición corrige la diferencia |

### Horarios de atención: `/schedules` (RF5)
Permisos de escritura: `schedules.manage` (administrador de clínica: cualquier profesional de su clínica) o `schedules.manage_own` (profesional: únicamente su propio `userId`). Lectura: administrador de clínica y recepción, de cualquier profesional de su clínica; el profesional, solo la suya.

Cada bloque se recibe en la fecha (`YYYY-MM-DD`) y hora (`HH:MM`, 24 h) locales de la clínica y se convierte a instantes absolutos con `clinics.time_zone`. Puede haber varios bloques en el mismo día (jornada partida), pero no pueden solaparse entre sí (`ex_schedules_overlap`).

#### `GET /schedules?professionalId=…&from=…&to=…` (RF5)
Lista los bloques de horario de la clínica del token, con filtros opcionales por profesional y rango de fechas (`YYYY-MM-DD`). Cada bloque: `{scheduleId, professionalId, date, startTime, endTime, start, end, createdAt, updatedAt}`.

Un profesional con `schedules.manage_own` solo lee su propio horario: sin `professionalId` recibe sus bloques, y con el de otro profesional, 403 "Solo puede consultar su propio horario". El 403 se decide sin buscar al otro profesional, así que no revela si existe.

#### `POST /schedules` (RF5)
```json
{
  "professionalId": 6,
  "date": "2026-11-20",
  "startTime": "08:00",
  "endTime": "12:00"
}
```

#### `PATCH /schedules/{scheduleId}` y `DELETE /schedules/{scheduleId}` (RF5, I3)
`PATCH` recibe uno o más de `{date, startTime, endTime}`. Si al recortar o eliminar un bloque quedarían citas reservadas fuera del horario del profesional, el trigger `trg_professional_schedules_guard` rechaza la operación con `MC006` (409). Tras cada `COMMIT` se incrementa la versión de agenda en Redis (`I8`).

| Código | Caso |
|---|---|
| 200 / 201 / 204 | Bloque listado, actualizado, creado o eliminado |
| 400 | Body o parámetros inválidos, o `startTime >= endTime` |
| 403 | Sin permiso, o un profesional con `schedules.manage_own` intenta consultar o gestionar el horario de otro profesional |
| 404 | El profesional o el bloque no existe o pertenece a otra clínica (I5) |
| 409 | El bloque se solapa con otro del mismo profesional (`ex_schedules_overlap`), o tiene citas reservadas que quedarían fuera del horario (`MC006`, I3) |

### Bloqueos de agenda: `/blockades` (RF6)
Mismos permisos que `/schedules`. Un bloqueo retira disponibilidad (RF7) e impide nuevas reservas en ese periodo (I3), pero **no cancela** las citas ya reservadas que caen dentro: esas citas quedan en estado `reservada` y se devuelven en `conflicts` para que recepción las reprograme (RF6, RF10).

#### `GET /blockades?professionalId=…&from=…&to=…` y `GET /blockades/conflicts?professionalId=…&blockadeId=…` (RF6)
`GET /blockades` lista los bloqueos de la clínica junto con sus citas reservadas en conflicto (`conflicts`). `GET /blockades/conflicts` devuelve directamente las citas reservadas que se cruzan con algún bloqueo vigente.

Un profesional con `schedules.manage_own` solo lee sus propios bloqueos y conflictos: sin `professionalId` recibe los suyos, con el de otro profesional recibe 403 "Solo puede consultar sus propios bloqueos", y con el `blockadeId` de un bloqueo de otro profesional recibe 404, la misma respuesta que para un bloqueo que no existe. Así no ve el motivo (`reason`) de las ausencias de sus colegas ni los pacientes de sus citas.

#### `POST /blockades` y `DELETE /blockades/{blockadeId}` (RF6)
Acepta `date` (bloqueo dentro de un mismo día) o el par `startDate` y `endDate` (ausencias de varios días):
```json
{
  "professionalId": 6,
  "date": "2026-11-20",
  "startTime": "09:00",
  "endTime": "11:00",
  "reason": "Capacitación extraordinaria"
}
```

| Código | Caso |
|---|---|
| 200 / 201 / 204 | Lista de bloqueos/conflictos, bloqueo creado (con `conflicts: [...]`) o bloqueo eliminado |
| 400 | Body o parámetros inválidos, o el fin del bloqueo no es posterior al inicio |
| 403 | Sin permiso, o un profesional con `schedules.manage_own` intenta consultar o gestionar bloqueos de otro profesional |
| 404 | El profesional o el bloqueo no existe o pertenece a otra clínica (I5); para un profesional, también el bloqueo de otro profesional en `GET /blockades/conflicts` |

### `POST /appointments` (RF9)
Permiso `appointments.manage` (administrador de clínica y recepción). Reserva una cita en la clínica del token.
```json
{
  "patientId": 1,
  "professionalId": 6,
  "serviceId": 1,
  "start": "2026-11-12T09:00:00-06:00",
  "description": "Control"
}
```
- `start`: instante de inicio con zona horaria (`-06:00` o `Z`). Uno sin zona se rechaza, porque sería ambiguo.
- El fin no se envía: lo calcula la base con la duración del servicio (I4). Un campo `end` se rechaza con 400.
- `description` es opcional (hasta 500 caracteres).
- Dos reservas simultáneas del mismo espacio: la base deja pasar exactamente una; la otra recibe 409 (pregunta
  rectora, I1).

| Código | Caso |
|---|---|
| 201 | Concedida. Devuelve `{appointmentId, patientId, professionalId, serviceId, status: "reservada", start, end, description}` y el header `Location` |
| 400 | Solicitud inválida: body inválido, inicio en el pasado, el profesional no atiende ese servicio, o la cita cae fuera de su horario o dentro de un bloqueo (I3) |
| 404 | El paciente, el profesional o el servicio no existe, está dado de baja o es de otra clínica (I5) |
| 409 | Espacio ya tomado: el profesional ya tiene una cita que se cruza (I1); o el paciente ya tiene otra cita a esa hora (I2) |

### Cambios de estado de una cita (RF11, RF12, RF13)
Desde `reservada` se puede pasar a `cancelada`, `atendida`, `ausente` o `reprogramada`; esos cuatro estados son
finales y no admiten más cambios (RF13). Las dos rutas responden la cita con su estado nuevo:
`{appointmentId, patientId, professionalId, serviceId, status, start, end, description, cancelReason, cancelledBy, cancelledAt}`.
Al salir de `reservada`, el espacio queda libre de inmediato para otra reserva (I7).

#### `POST /appointments/{id}/cancel` (RF11)
Permiso `appointments.manage` (administrador de clínica y recepción). Body: `{"reason": "El paciente pidió cancelar"}`
(obligatorio, hasta 500 caracteres). Queda registrado quién canceló (`cancelledBy`) y cuándo (`cancelledAt`).

#### `POST /appointments/{id}/outcome` (RF12)
Permiso `appointments.outcome` (administrador de clínica, recepción y profesional, según la matriz). Body:
`{"outcome": "atendida"}` o `{"outcome": "ausente"}`. Solo se admite una vez pasada la hora de inicio.

| Código | Caso |
|---|---|
| 200 | Aplicado. Devuelve la cita con su estado nuevo |
| 400 | Body inválido (falta el motivo, desenlace distinto de `atendida` o `ausente`) o id que no es un número |
| 404 | La cita no existe o es de otra clínica (I5) |
| 409 | La cita ya está en un estado final (RF13), o se registra el desenlace antes de la hora de inicio (RF12) |

### `POST /appointments/{id}/reschedule` (RF10)
Permiso `appointments.manage` (administrador de clínica y recepción). Mueve una cita reservada a otro espacio:
```json
{
  "start": "2026-11-12T10:00:00-06:00",
  "professionalId": 7
}
```
- `start`: el nuevo inicio, con zona horaria. El fin lo sigue calculando la base (I4).
- `professionalId` es opcional: otro profesional de la clínica que atienda el mismo servicio. Si no se envía, se
  conserva el profesional. El paciente, el servicio y la descripción siempre se conservan.
- En una sola transacción, la original pasa a `reprogramada` y se crea la nueva, que apunta a ella
  (`rescheduledFromId`). Si la nueva no se puede crear, la original sigue `reservada`: nunca quedan las dos ni
  ninguna. Como la original libera su espacio primero, la nueva puede cruzarse con ella (por ejemplo, correrla
  quince minutos).
- Dos reprogramaciones simultáneas de la misma cita: gana una y la otra recibe 409.

| Código | Caso |
|---|---|
| 201 | Reprogramada. Devuelve la cita nueva, `{appointmentId, patientId, professionalId, serviceId, status: "reservada", start, end, description, rescheduledFromId}`, y el header `Location` |
| 400 | Body inválido (sin `start`, inicio sin zona horaria, un campo que no se admite como `end` o `serviceId`), id que no es un número, inicio en el pasado, el profesional no atiende ese servicio, o el nuevo espacio cae fuera del horario o dentro de un bloqueo (I3) |
| 404 | La cita, o el profesional indicado, no existe o es de otra clínica (I5) |
| 409 | La cita ya está en un estado final, por ejemplo ya reprogramada o cancelada (RF13); o el nuevo espacio está tomado (I1, I2) |

### Disponibilidad (RF7, RF8)
Permiso `availability.read` (administrador de clínica, recepción y profesional). Solo lectura. Un espacio libre sale
del horario del profesional (RF5), menos sus bloqueos (RF6) y menos sus citas `reservada`; una cita cancelada o
reprogramada ya no ocupa su espacio (I7). Los huecos libres se cortan en espacios seguidos del largo del servicio,
desde el inicio de cada hueco; lo que sobra al final de un hueco no alcanza para un espacio. Los espacios que ya
empezaron no se devuelven.

Las fechas (`date`, `from`, `to`) son días `YYYY-MM-DD` en la hora local de la clínica. Cada espacio es
`{start, end}`, dos instantes ISO 8601 en UTC, en el mismo formato que la reserva: el `start` de un espacio se puede
mandar tal cual a `POST /appointments`.

Los huecos libres de cada profesional y día se guardan en Redis durante 60 segundos (caché de RF7, ver "Decisión:
caché de disponibilidad" en `docs/comparacion-arquitecturas.md`). Toda reserva, cancelación, reprogramación o
desenlace invalida de inmediato la copia de ese día, así que la siguiente consulta ya refleja el cambio (I8). Si
Redis no está disponible, la consulta se calcula en la base y responde igual. El header `X-MediCitas-Cache` dice de
dónde salió cada respuesta:

| Valor | Significado |
|---|---|
| `hit` | Todos los huecos salieron de Redis |
| `miss` | Alguno se calculó en la base y quedó guardado |
| `off` | Redis no estaba disponible: todo se calculó en la base, sin guardar |

#### `GET /availability/professionals/{professionalId}?serviceId=…&date=…` (RF7)
Espacios libres de un profesional en una fecha, para uno de sus servicios.
```json
{
  "professionalId": 6,
  "serviceId": 2,
  "date": "2026-11-12",
  "durationMinutes": 30,
  "slots": [
    { "start": "2026-11-12T14:30:00.000Z", "end": "2026-11-12T15:00:00.000Z" },
    { "start": "2026-11-12T16:00:00.000Z", "end": "2026-11-12T16:30:00.000Z" }
  ]
}
```
Un día sin horario, ya pasado o completamente ocupado responde 200 con `slots: []`.

#### `GET /availability/services/{serviceId}?from=…&to=…` (RF8)
Profesionales que atienden el servicio y tienen al menos un espacio entre `from` y `to` (inclusive, como máximo 31
días), con los días que tienen espacios. Cada día trae los mismos espacios que daría RF7. Un profesional sin
espacios en el rango no aparece.
```json
{
  "serviceId": 2,
  "from": "2026-11-12",
  "to": "2026-11-18",
  "durationMinutes": 30,
  "professionals": [
    {
      "professionalId": 6,
      "name": "Laura Mora Jiménez",
      "days": [{ "date": "2026-11-12", "slots": [{ "start": "…", "end": "…" }] }]
    }
  ]
}
```

| Código | Caso |
|---|---|
| 200 | Devuelve los espacios, aunque la lista esté vacía |
| 400 | Parámetros inválidos (falta uno, fecha imposible como `2030-02-30`, id que no es un número, un parámetro que no se admite como `clinicId`), el profesional no atiende ese servicio (RF7), o en RF8 un rango al revés o de más de 31 días |
| 404 | El profesional o el servicio no existe, está dado de baja o es de otra clínica (I5) |

### Historial de citas de un paciente: `GET /appointments?patientId=…` (RF16)
Permiso `patient_history.read` (administrador de clínica, recepción y profesional). Devuelve todas las citas del paciente en la clínica del token, en orden cronológico y en cualquiera de los cinco estados (`reservada`, `atendida`, `ausente`, `cancelada`, `reprogramada`), incluyendo `professionalName`, `serviceName`, `cancelReason` y `rescheduledFromId`. No lee `patient_contacts` (dato sensible auditable en `clinical`, RF18).

| Código | Caso |
|---|---|
| 200 | Lista de citas del paciente (vacía si aún no tiene citas) |
| 400 | Falta `patientId`, no es un número válido o se envía un parámetro no permitido (`clinicId`) |
| 404 | El paciente no existe o pertenece a otra clínica (I5) |

### Pacientes: `/patients` (RF14, RF18)
Lectura (`GET /patients`, `GET /patients/genders`, `GET /patients/{patientId}`): permiso `patients.read` (administrador de clínica, recepción y profesional). Escritura (`POST /patients`, `PATCH /patients/{patientId}`): permiso `patients.write` (administrador de clínica y recepción).

- `GET /patients` devuelve el directorio de pacientes de la clínica sin sus datos de contacto (`{patientId, identification, name, lastName, birthDate, genderId, gender, isActive, createdAt, updatedAt}`), para no generar lecturas masivas de datos sensibles en la bitácora.
- `GET /patients/{patientId}` devuelve el paciente junto con sus contactos activos (`contacts: [{contactId, type, value}]`) y registra en `clinical.audit_logs` un evento `read` por cada contacto leído dentro de la misma transacción (RF18).
- `POST /patients` crea el paciente y sus contactos (`telefono` o `email`), registrando en `audit_logs` un evento `create` por cada contacto creado:
```json
{
  "identification": "1-1234-5678",
  "name": "María",
  "lastName": "Vargas Mora",
  "birthDate": "1992-05-14",
  "gender": "femenino",
  "contacts": [
    { "type": "telefono", "value": "+506 8888 1234" },
    { "type": "email", "value": "maria.vargas@example.com" }
  ]
}
```
- `PATCH /patients/{patientId}` actualiza los datos personales, el estado (`isActive`) y/o la lista de contactos (`contacts`). Los contactos que se retiran reciben baja lógica (`is_active = false`, evento `delete` en `audit_logs`) y los nuevos se insertan (evento `create` en `audit_logs`).

| Código | Caso |
|---|---|
| 200 / 201 | Paciente(s) consultado(s), creado o actualizado |
| 400 | Body inválido, `birthDate` en el futuro o contactos duplicados en la solicitud |
| 403 | Rol sin permiso (`professional` al intentar crear o editar pacientes) |
| 404 | El paciente no existe o pertenece a otra clínica (I5) |
| 409 | Ya existe un paciente con esa `identification` en la misma clínica (`uq_patients_clinic_identification`) |

### Notas clínicas: `/clinical-notes` (RF15, RF18)

**Quién puede usarlas.** Solo los profesionales, con el permiso `clinical_notes.write_own`, y únicamente sobre las
citas que **ellos mismos atendieron**, como pide la matriz ("solo de citas propias"). Recepción y el administrador de la
clínica reciben 403. Para otro profesional, la nota de una cita ajena responde 404, igual que una que no existe (I5).

**Bitácora (RF18).** Cada creación, lectura y corrección deja una fila en `audit_logs`, en la misma transacción. Esa
fila registra quién, sobre cuál paciente, qué hizo y cuándo, **nunca el texto de la nota**.

Cada nota se responde así:
`{clinicalNoteId, appointmentId, patientId, text, createdAt, updatedAt}`.

#### `POST /clinical-notes` (RF15)
```json
{ "appointmentId": 812, "text": "Dolor lumbar leve. Reposo y control en dos semanas." }
```
`text` lleva entre 1 y 10 000 caracteres. La cita tiene que estar **atendida**, y cada cita tiene una sola nota.

#### `GET /clinical-notes/{id}` y `GET /clinical-notes?appointmentId=…` (RF15)
Devuelven la nota por su id o por su cita. Como cada cita tiene una sola nota, buscarla por la cita sirve para abrirla
desde la agenda. Cada lectura queda registrada en la bitácora.

#### `PATCH /clinical-notes/{id}` (RF15)
Recibe `{ "text": "…" }`. Solo el autor corrige su nota, y cada corrección queda registrada en la bitácora.

| Código | Caso |
|---|---|
| 200 / 201 | Nota leída, corregida o creada; la creación devuelve el header `Location` |
| 400 | Cuerpo o parámetros inválidos: sin `text`, `text` vacío o de más de 10 000 caracteres, ids inválidos o un campo que no se admite, como `clinicId` |
| 403 | El rol no es `professional` |
| 404 | La cita o la nota no existe, es de otra clínica o es de una cita de otro profesional (I5) |
| 409 | La cita no está atendida, o ya tiene una nota |

### `GET /agenda?date=…` (RF20)
Permiso `agenda.read` (administrador de clínica y recepción) o `agenda.read_own` (profesional). La agenda del día:
las citas que empiezan ese día en la hora local de la clínica, **en todos los estados** (también canceladas y
reprogramadas), ordenadas por hora.

- `date`: día `YYYY-MM-DD` (obligatorio).
- `professionalId`: opcional.
  - Con `agenda.read`: con él, solo las de ese profesional; sin él, las de toda la clínica.
  - Con `agenda.read_own`, el profesional **solo ve su propia agenda**, como dice el §2 del enunciado: sin
    `professionalId` recibe la suya, y con el de otro profesional recibe 403.

```json
{
  "date": "2026-11-12",
  "professionalId": 6,
  "appointments": [
    {
      "appointmentId": 812,
      "start": "2026-11-12T14:00:00.000Z",
      "end": "2026-11-12T14:30:00.000Z",
      "status": "reservada",
      "description": "Control",
      "professional": { "professionalId": 6, "name": "Laura Mora Jiménez" },
      "patient": { "patientId": 1, "name": "Carlos Chaves Ramos" },
      "service": { "serviceId": 2, "name": "Consulta general" }
    }
  ]
}
```

No incluye los contactos del paciente, porque leerlos se registraría en la bitácora (RF18).

| Código | Caso |
|---|---|
| 200 | La agenda, aunque esté vacía |
| 400 | Parámetros inválidos: falta `date`, fecha imposible, `professionalId` que no es un número o un parámetro que no se admite, como `clinicId` |
| 403 | Sin permiso, o un profesional pide la agenda de otro profesional. Responde 403 exista o no ese profesional, así que no revela nada de otra clínica (I5) |
| 404 | Con `agenda.read`: el profesional no existe o es de otra clínica (I5) |

### `GET /reports/appointments-by-status?from=…&to=…` (RF21)
Permiso `reports.read` (solo el administrador de clínica). Cuenta por estado las citas que empiezan entre `from` y
`to`, inclusive y en la hora local de la clínica, con un rango de **como máximo 366 días**. Con `professionalId`,
solo las de ese profesional. Los cinco estados aparecen siempre, aunque den cero.

```json
{
  "from": "2026-11-01",
  "to": "2026-11-30",
  "professionalId": null,
  "total": 177,
  "byStatus": { "reservada": 30, "atendida": 120, "ausente": 15, "cancelada": 8, "reprogramada": 4 }
}
```

Es una consulta agregada sobre la base transaccional, como pide el enunciado: la analítica real es de la Etapa 2.
Recorre el índice `ix_appointments_clinic_start`; un año de la clínica de San José del seed (1 444 citas) se cuenta
en ~4 ms.

| Código | Caso |
|---|---|
| 200 | Los conteos |
| 400 | Parámetros inválidos, un rango al revés o de más de 366 días |
| 403 | El rol no tiene `reports.read` (recepción, profesional) |
| 404 | El profesional no existe o es de otra clínica (I5) |

### Consulta de la bitácora de auditoría: `GET /audit` (RF19)
Permiso `audit.read`, que solo tiene el administrador de la clínica. Devuelve la bitácora de su clínica, de la entrada
más nueva a la más antigua, paginada. Todos los filtros son opcionales y se pueden combinar:

- `userId`: lo que hizo un usuario;
- `patientId`: lo que se hizo sobre un paciente;
- `from` y `to`: días `YYYY-MM-DD` en la hora local de la clínica, inclusive, igual que en RF21;
- `limit`: el tamaño de la página;
- `beforeId`: la página siguiente. Se pasa el `nextBeforeId` de la respuesta anterior.

```json
{
  "entries": [
    {
      "logId": 5120,
      "createdAt": "2026-11-12T17:40:11.512Z",
      "userId": 3,
      "userName": "Ana Rojas",
      "event": "read",
      "dataObject": "patient_contact",
      "objectId": 42,
      "patientId": 7,
      "description": "Lectura de contacto (telefono) del paciente",
      "metadata": { "type": "telefono" }
    }
  ],
  "nextBeforeId": 5120
}
```

Si `nextBeforeId` es `null`, no hay más páginas. Un filtro que apunta a un usuario o paciente de otra clínica devuelve
una lista vacía, porque todo se filtra por la clínica del token (I5).

| Código | Caso |
|---|---|
| 200 | La página, aunque esté vacía |
| 400 | Parámetros inválidos: fecha imposible, `from` posterior a `to`, `limit` fuera de rango, ids no numéricos o un parámetro que no se admite, como `clinicId` |
| 401 / 403 | Sin token, o el rol no es el administrador de la clínica |

### Verificación de la bitácora de auditoría (Módulo §9, I6)

#### `GET /audit/verify`
Permiso `audit.read` (administrador de clínica). Recorre la cadena de huellas SHA-256 de `clinical.audit_logs`
de la clínica del token mediante la función SQL `clinical.verify_audit_chain(clinic_id)` y comprueba dos cosas
en cada fila: que `prev_hash` coincida con `row_hash` del registro previo de la clínica (`NULL` en el primero),
y que `row_hash` coincida con el SHA-256 recalculado sobre las columnas del registro. Si alguien con acceso
administrativo a PostgreSQL desactivó el trigger `trg_audit_logs_append_only` y alteró o borró un registro, la
respuesta señala el primer `log_id` roto.

```json
{
  "clinicId": 1,
  "valid": true,
  "checkedCount": 312,
  "lastLogId": 934,
  "lastRowHash": "a1b2c3d4e5f6...",
  "firstBrokenLogId": null,
  "failureReason": null
}
```

| Código | Caso |
|---|---|
| 200 | Devuelve el estado de integridad de la cadena (`valid: true` o `valid: false` con `firstBrokenLogId` y `failureReason`) |
| 400 | Se enviaron parámetros no admitidos en el query string (por ejemplo, `clinicId`) |
| 401 / 403 | Sin token válido o sin el permiso `audit.read` |
