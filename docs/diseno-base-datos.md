# Diseño de la base de datos (PostgreSQL)

### Convenciones
- Nombres: este documento usa camelCase; en SQL (`db/sql/01-schema.sql`) se escriben en snake_case
  (`clinicId` → `clinic_id`, `ServicesPerProfessionals` → `services_per_professionals`), porque PostgreSQL
  convierte a minúsculas todo identificador sin comillas.
- [tenant]: el tenant es la clínica. Las tablas marcadas con [tenant] contienen datos que pertenecen a una sola
  clínica y llevan la columna `clinicId`. Las tablas sin la marca son catálogos globales (países, especialidades,
  estados de cita...) o heredan la clínica de su tabla padre (se indica como "tenant implícito").
- NOT NULL por defecto: toda columna es `NOT NULL` salvo que diga explícitamente `NULL`.
- Extensión `btree_gist`: el esquema debe ejecutar `CREATE EXTENSION IF NOT EXISTS btree_gist;` antes de crear
  las tablas. Es necesaria para las restricciones `EXCLUDE` y los índices GiST que combinan un entero (`=`) con un
  rango (`&&`).
- Tipos: las PK son `INT GENERATED ALWAYS AS IDENTITY` (`BIGINT` en tablas de alto volumen; `SMALLINT` con valores fijos en catálogos que el código referencia por id). Todo instante es `TIMESTAMPTZ` y todo intervalo de tiempo es `TSTZRANGE` con límites `[inicio, fin)`.
- Columnas de control: `isActive` es `DEFAULT true` (baja lógica), `createdAt` y `updatedAt` son
  `DEFAULT now()`, y `updatedBy` es obligatorio. Los registros que crea el seed apuntan al usuario `Sistema`
  (userId 1). Las FKs de `updatedBy` son `DEFERRABLE INITIALLY DEFERRED` porque `Roles` y `Users` se referencian
  mutuamente: el seed inserta los roles y el usuario `Sistema` en la misma transacción y la FK se revisa al confirmar.
- Notación de FKs: una FK simple se marca en la columna como `(FK → Tabla)`. Una columna que forma parte de una
  FK compuesta se marca `(FK compuesta)` y la FK se declara al final de la tabla como `FK (a, b) → Tabla(x, y)`,
  que es una sola FK de dos columnas.
- Las credenciales (contraseña, sesiones, login) viven en Keycloak, no en este modelo.

==============================================================
|        			    GEOGRAPHY			                  |
==============================================================

## Countries
- countryId : INT GENERATED ALWAYS AS IDENTITY (PK)
- isoCode : CHAR(3) UNIQUE
- countryName : VARCHAR(50)
- isActive : BOOLEAN
- createdAt : TIMESTAMPTZ
- updatedAt : TIMESTAMPTZ
- updatedBy : INT (FK → Users)

## States
- stateId : INT GENERATED ALWAYS AS IDENTITY (PK)
- countryId : INT (FK → Countries)
- stateName : VARCHAR(40)
- isActive : BOOLEAN
- createdAt : TIMESTAMPTZ
- updatedAt : TIMESTAMPTZ
- updatedBy : INT (FK → Users)

## Cities
- cityId : INT GENERATED ALWAYS AS IDENTITY (PK)
- stateId : INT (FK → States)
- cityName : VARCHAR(50)
- isActive : BOOLEAN
- createdAt : TIMESTAMPTZ
- updatedAt : TIMESTAMPTZ
- updatedBy : INT (FK → Users)

## Addresses
- addressId : INT GENERATED ALWAYS AS IDENTITY (PK)
- cityId : INT (FK → Cities)
- address : VARCHAR(100)
- zipCode : VARCHAR(20) NULL
- isActive : BOOLEAN
- createdAt : TIMESTAMPTZ
- updatedAt : TIMESTAMPTZ
- updatedBy : INT (FK → Users)

==============================================================
|        			        USERS 		                     |
==============================================================

## Permissions
- permissionId : INT GENERATED ALWAYS AS IDENTITY (PK)
- permissionName : VARCHAR(50) UNIQUE
- description : VARCHAR(200) NULL
- isActive : BOOLEAN
- createdAt : TIMESTAMPTZ
- updatedAt : TIMESTAMPTZ
- updatedBy : INT (FK → Users)

## Roles (1 platform_admin, 2 clinic_admin, 3 reception, 4 professional)
Ids fijos porque las restricciones `CHECK` de `Users` y `Professionals` los usan como constantes.
- roleId : SMALLINT (PK)
- roleName : VARCHAR(50) UNIQUE - mismo nombre que el rol en Keycloak
- description : VARCHAR(150) NULL
- isActive : BOOLEAN
- createdAt : TIMESTAMPTZ
- updatedAt : TIMESTAMPTZ
- updatedBy : INT (FK → Users)

## PermissionsPerRoles
- permissionPerRoleId : INT GENERATED ALWAYS AS IDENTITY (PK)
- roleId : SMALLINT (FK → Roles)
- permissionId : INT (FK → Permissions)
- isActive : BOOLEAN
- createdAt : TIMESTAMPTZ
- updatedAt : TIMESTAMPTZ
- updatedBy : INT (FK → Users)
- UNIQUE (roleId, permissionId)

## Users
- userId : INT GENERATED ALWAYS AS IDENTITY (PK)
- keycloakSub : UUID UNIQUE - identificador que emite Keycloak (claim `sub`)
- clinicId : INT (FK → Clinics) NULL - NULL solo para el administrador de plataforma (RF2: un usuario pertenece a exactamente una clínica)
- roleId : SMALLINT (FK → Roles)
- name : VARCHAR(50)
- lastName : VARCHAR(50)
- isActive : BOOLEAN - baja lógica (RF2)
- createdAt : TIMESTAMPTZ
- updatedAt : TIMESTAMPTZ
- updatedBy : INT (FK → Users)
- UNIQUE (clinicId, userId) - destino de las FKs compuestas que garantizan el mismo tenant
- UNIQUE (userId, roleId) - destino de la FK de `Professionals` que garantiza el rol
- CHECK ((roleId = 1) = (clinicId IS NULL)) - el administrador de plataforma, y solo él, no tiene clínica

Usuario `Sistema` (userId 1): primer registro del seed, con rol `platform_admin`, `isActive = false`, `keycloakSub`
igual al UUID nulo (`00000000-0000-0000-0000-000000000000`, que ningún token de Keycloak trae) y `updatedBy`
apuntándose a sí mismo. No puede iniciar sesión; solo sirve como autor de los datos iniciales.

## Professionals (especialización 1:1 de Users; tenant implícito vía Users)
La PK es el mismo `userId`: un profesional es un usuario con datos extra. No guarda `clinicId`, porque ya
viene de `Users`. En las demás tablas, la columna `professionalId` contiene ese `userId` y lleva dos FKs:
- `(clinicId, professionalId) → Users(clinicId, userId)`: el profesional es de la misma clínica (I5).
- `professionalId → Professionals(userId)`: ese usuario realmente es un profesional.

- userId : INT (PK, FK → Users)
- roleId : SMALLINT DEFAULT 4 - columna que solo existe para la restricción de rol
- licenseNumber : VARCHAR(30) - código del colegio profesional
- isActive : BOOLEAN
- createdAt : TIMESTAMPTZ
- updatedAt : TIMESTAMPTZ
- updatedBy : INT (FK → Users)
- CHECK (roleId = 4)
- FK (userId, roleId) → Users(userId, roleId) - solo un usuario con rol `professional` puede estar aquí; si luego se le intenta cambiar el rol en `Users`, el par (userId, 4) sigue referenciado y el cambio se rechaza

## SpecialtiesPerProfessionals (tenant implícito vía professionalId)
Sin `clinicId`: las especialidades son un catálogo global y esta tabla solo se consulta a través del profesional
(ver la regla de `clinicId` en Normalización).
- specialtyPerProfessionalId : INT GENERATED ALWAYS AS IDENTITY (PK)
- professionalId : INT (FK → Professionals(userId))
- specialtyId : INT (FK → Specialties)
- isActive : BOOLEAN
- createdAt : TIMESTAMPTZ
- updatedAt : TIMESTAMPTZ
- updatedBy : INT (FK → Users)
- UNIQUE (professionalId, specialtyId)

## ServicesPerProfessionals [tenant] (RF4: servicios que el profesional está habilitado para atender)
- servicePerProfessionalId : INT GENERATED ALWAYS AS IDENTITY (PK)
- clinicId : INT (FK compuesta)
- professionalId : INT (FK compuesta)
- serviceId : INT (FK compuesta)
- isActive : BOOLEAN
- createdAt : TIMESTAMPTZ
- updatedAt : TIMESTAMPTZ
- updatedBy : INT (FK → Users)
- FK (clinicId, professionalId) → Users(clinicId, userId)
- FK professionalId → Professionals(userId)
- FK (clinicId, serviceId) → Services(clinicId, serviceId)
- UNIQUE (clinicId, professionalId, serviceId) - evita asociar dos veces el mismo servicio y es el destino de la FK desde Appointments

==============================================================
|        			   AGENDA (horarios y bloqueos)          |
==============================================================

## ProfessionalSchedules [tenant] (RF5: bloques de atención, varios por día, pueden variar de una semana a otra)
Cada fila es un bloque concreto de atención (p. ej. lunes 2026-11-02 08:00–12:00). El horario semanal se define
cargando los bloques de esa semana; si la semana siguiente cambia, se cargan otros bloques. Los bloques se generan
a partir de la hora local de la clínica (`Clinics.timeZone`) y se guardan como instantes absolutos.
- scheduleId : INT GENERATED ALWAYS AS IDENTITY (PK)
- clinicId : INT (FK compuesta)
- professionalId : INT (FK compuesta)
- period : TSTZRANGE - `[inicio, fin)` del bloque
- createdAt : TIMESTAMPTZ
- updatedAt : TIMESTAMPTZ
- updatedBy : INT (FK → Users)
- FK (clinicId, professionalId) → Users(clinicId, userId)
- FK professionalId → Professionals(userId)
- CHECK (NOT isempty(period)) - un rango vacío (`[08:00, 08:00)`) es un valor válido distinto de NULL; se prohíbe porque un bloque de cero minutos no tiene sentido y además nunca se solaparía con nada
- EXCLUDE USING gist (professionalId WITH =, period WITH &&) - un profesional no tiene bloques solapados

## Blockades [tenant] (RF6: vacaciones o permisos)
- blockadeId : INT GENERATED ALWAYS AS IDENTITY (PK)
- clinicId : INT (FK compuesta)
- professionalId : INT (FK compuesta)
- period : TSTZRANGE - `[inicio, fin)` del bloqueo
- reason : TEXT NULL
- createdAt : TIMESTAMPTZ
- updatedAt : TIMESTAMPTZ
- updatedBy : INT (FK → Users)
- FK (clinicId, professionalId) → Users(clinicId, userId)
- FK professionalId → Professionals(userId)
- CHECK (NOT isempty(period))

==============================================================
|        				   PATIENTS                          |
==============================================================

## Patients [tenant] (RF14 — no son usuarios del sistema, no tienen credenciales)
- patientId : INT GENERATED ALWAYS AS IDENTITY (PK)
- clinicId : INT (FK → Clinics)
- identification : VARCHAR(30)
- name : VARCHAR(50)
- lastName : VARCHAR(50)
- birthDate : DATE
- genderId : SMALLINT (FK → Genders) NULL - NULL si el paciente no lo indica
- isActive : BOOLEAN
- createdAt : TIMESTAMPTZ
- updatedAt : TIMESTAMPTZ
- updatedBy : INT (FK → Users)
- UNIQUE (clinicId, identification)
- UNIQUE (clinicId, patientId) - destino de las FKs compuestas

## Genders (femenino, masculino, otro, prefiere no decir)
- genderId : SMALLINT (PK)
- genderName : VARCHAR(30) UNIQUE

## ContactTypes (Telefono, email)
- contactTypeId : INT GENERATED ALWAYS AS IDENTITY (PK)
- contactTypeName : VARCHAR(50) UNIQUE
- isActive : BOOLEAN
- createdAt : TIMESTAMPTZ
- updatedAt : TIMESTAMPTZ
- updatedBy : INT (FK → Users)

## PatientContacts [tenant] (dato sensible: toda lectura/escritura se registra en la bitácora, RF18)
- contactId : INT GENERATED ALWAYS AS IDENTITY (PK)
- clinicId : INT (FK compuesta)
- patientId : INT (FK compuesta)
- contactTypeId : INT (FK → ContactTypes)
- contactValue : VARCHAR(320) - 320 por el máximo de un correo (RFC 5321)
- isActive : BOOLEAN
- createdAt : TIMESTAMPTZ
- updatedAt : TIMESTAMPTZ
- updatedBy : INT (FK → Users)
- FK (clinicId, patientId) → Patients(clinicId, patientId)

## ProfessionalContacts [tenant] (para que recepción pueda contactar al profesional)
Tabla separada de `PatientContacts` porque tienen reglas distintas: los contactos de pacientes van a la
bitácora (RF18) y los de profesionales no; y así cada FK es obligatoria en lugar de tener dos FKs opcionales.
- contactId : INT GENERATED ALWAYS AS IDENTITY (PK)
- clinicId : INT (FK compuesta)
- professionalId : INT (FK compuesta)
- contactTypeId : INT (FK → ContactTypes)
- contactValue : VARCHAR(320)
- isActive : BOOLEAN
- createdAt : TIMESTAMPTZ
- updatedAt : TIMESTAMPTZ
- updatedBy : INT (FK → Users)
- FK (clinicId, professionalId) → Users(clinicId, userId)
- FK professionalId → Professionals(userId)
- UNIQUE (professionalId, contactTypeId, contactValue)

==============================================================
|        			 Clinics and appointments                |
==============================================================
## Clinics
- clinicId : INT GENERATED ALWAYS AS IDENTITY (PK)
- clinicCode : VARCHAR(30) UNIQUE - identificador de la clínica (RF1)
- clinicName : VARCHAR(75)
- timeZone : VARCHAR(64) - nombre IANA, p. ej. `America/Costa_Rica`; el backend lo valida contra `pg_timezone_names`
- isActive : BOOLEAN
- createdAt : TIMESTAMPTZ
- updatedAt : TIMESTAMPTZ
- updatedBy : INT (FK → Users)

## ClinicsAddresses
- clinicAddressId : INT GENERATED ALWAYS AS IDENTITY (PK)
- clinicId : INT (FK → Clinics)
- addressId : INT (FK → Addresses)
- isActive : BOOLEAN
- createdAt : TIMESTAMPTZ
- updatedAt : TIMESTAMPTZ
- updatedBy : INT (FK → Users)

## Specialties
- specialtyId : INT GENERATED ALWAYS AS IDENTITY (PK)
- specialtyName : VARCHAR(50) UNIQUE

## Services [tenant] (RF3)
- serviceId : INT GENERATED ALWAYS AS IDENTITY (PK)
- clinicId : INT (FK → Clinics)
- serviceName : VARCHAR(63)
- durationMinutes : INT
- specialtyId : INT (FK → Specialties)
- isActive : BOOLEAN
- createdAt : TIMESTAMPTZ
- updatedAt : TIMESTAMPTZ
- updatedBy : INT (FK → Users)
- CHECK (durationMinutes > 0)
- UNIQUE (clinicId, serviceId) - destino de las FKs compuestas

## AppointmentStatuses (1 reservada, 2 atendida, 3 ausente, 4 cancelada, 5 reprogramada)
- appointmentStatusId : SMALLINT (PK)
- statusName : VARCHAR(12) UNIQUE
- isFinal : BOOLEAN - los cuatro estados finales no admiten salida (RF13)

## Appointments [tenant]
- appointmentId : BIGINT GENERATED ALWAYS AS IDENTITY (PK)
- clinicId : INT (FK compuesta)
- patientId : INT (FK compuesta)
- professionalId : INT (FK compuesta)
- serviceId : INT (FK compuesta)
- appointmentStatusId : SMALLINT (FK → AppointmentStatuses) DEFAULT 1
- period : TSTZRANGE - `[inicio, inicio + duración del servicio)`; lo calcula un trigger, la aplicación solo envía el inicio (I4)
- appointmentDescription : TEXT NULL - motivo de la consulta
- cancelReason : TEXT NULL (RF11)
- cancelledBy : INT (FK compuesta) NULL (RF11)
- cancelledAt : TIMESTAMPTZ NULL
- rescheduledFromId : BIGINT (FK compuesta) NULL - la cita nueva apunta a la que reemplaza (RF10)
- createdAt : TIMESTAMPTZ
- updatedAt : TIMESTAMPTZ
- updatedBy : INT (FK → Users)
- FK (clinicId, patientId) → Patients(clinicId, patientId)
- FK (clinicId, professionalId) → Users(clinicId, userId)
- FK professionalId → Professionals(userId)
- FK (clinicId, serviceId) → Services(clinicId, serviceId)
- FK (clinicId, professionalId, serviceId) → ServicesPerProfessionals(clinicId, professionalId, serviceId) - solo se reserva un servicio que el profesional atiende
- FK (clinicId, cancelledBy) → Users(clinicId, userId) - quien cancela es de la misma clínica
- FK (clinicId, rescheduledFromId) → Appointments(clinicId, appointmentId) - la cita original es de la misma clínica
- UNIQUE (clinicId, appointmentId) - destino de las FKs compuestas
- UNIQUE (rescheduledFromId) - una cita solo se reprograma una vez
- CHECK ((appointmentStatusId = 4) = (cancelReason IS NOT NULL AND cancelledBy IS NOT NULL AND cancelledAt IS NOT NULL))
- EXCLUDE USING gist (professionalId WITH =, period WITH &&) WHERE (appointmentStatusId = 1) - I1
- EXCLUDE USING gist (patientId WITH =, period WITH &&) WHERE (appointmentStatusId = 1) - I2

Reprogramar (RF10) = en una sola transacción, pasar la cita original a `reprogramada` e insertar la nueva con
`rescheduledFromId`. Como la original deja de estar `reservada`, su espacio sale de la restricción `EXCLUDE` en el
mismo commit en que se ocupa el nuevo.

## ClinicalNotes [tenant] (RF15 — dato más sensible)
No guarda `professionalId`: el autor es, por definición, el profesional de la cita (`Appointments.professionalId`).
Guardarlo otra vez sería una copia que podría dejar de coincidir. El backend verifica que la cita esté `atendida` y
que el usuario del token sea su profesional antes de insertar.
- clinicalNoteId : BIGINT GENERATED ALWAYS AS IDENTITY (PK)
- clinicId : INT (FK compuesta)
- appointmentId : BIGINT (FK compuesta) UNIQUE - una nota por cita
- noteText : TEXT
- createdAt : TIMESTAMPTZ
- updatedAt : TIMESTAMPTZ
- updatedBy : INT (FK → Users)
- FK (clinicId, appointmentId) → Appointments(clinicId, appointmentId)

==============================================================
|        					logs              	 	         |
==============================================================
## eventTypes (read, create, update, ...)
- eventTypeId : SMALLINT (PK)
- name : VARCHAR(50) UNIQUE
- description : VARCHAR(150)

## dataObjects (clinical_note, patient_contact, ...)
- dataObjectId : SMALLINT (PK)
- name : VARCHAR(50) UNIQUE
- description : VARCHAR(100)

## auditLogs [tenant] (RF18 / RF19 / §9 — append-only protegida en el motor, I6, y con cadena de huellas SHA-256)
- logId : BIGINT GENERATED ALWAYS AS IDENTITY (PK)
- clinicId : INT (FK compuesta)
- userId : INT (FK compuesta) - quién
- eventTypeId : SMALLINT (FK → eventTypes) - qué acción
- dataObjectId : SMALLINT (FK → dataObjects) - sobre qué tipo de dato
- objectId : BIGINT - id del registro tocado (nota o contacto); sin FK porque puede apuntar a tablas distintas según `dataObjectId`
- patientId : INT (FK compuesta) - sobre cuál paciente
- description : VARCHAR(255)
- metadata : JSONB NULL
- createdAt : TIMESTAMPTZ DEFAULT now() - cuándo
- prevHash : CHAR(64) NULL - huella SHA-256 del registro anterior de la misma clínica (`NULL` en el primero)
- rowHash : CHAR(64) - huella SHA-256 del contenido del registro encadenada con `prevHash`
- FK (clinicId, userId) → Users(clinicId, userId)
- FK (clinicId, patientId) → Patients(clinicId, patientId)

Protección: ningún rol de la aplicación tiene `UPDATE`, `DELETE` ni `TRUNCATE` sobre esta tabla, un trigger
`BEFORE UPDATE OR DELETE` lanza una excepción (`MC005`) aunque alguien conceda el permiso por error (I6), y un
trigger `BEFORE INSERT` encadena cada fila con SHA-256 por clínica para detectar cualquier manipulación hecha por
fuera de la aplicación (Módulo §9).

Los errores internos de los servicios (las respuestas 5xx) no se guardan en la base: se escriben en la salida
estándar de cada contenedor, donde los recogen `docker compose logs` y `kubectl logs`.

==============================================================
|        					ÍNDICES              	 	     |
==============================================================

Postgres crea automáticamente un índice por cada PK, `UNIQUE` y `EXCLUDE`, pero no por cada FK. Cada índice se
justifica abajo con `EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)` sobre los datos semilla de `db/sql/04-seed.sql`
(`appointments`: 4 014 filas; `audit_logs`: 5 331; `clinical_notes`: 1 317; `professional_schedules`: 816;
`patient_contacts`: 407; `patients`: 240).

### Creados por restricciones (no se declaran aparte)
| Índice | Tipo | Consulta que sirve |
|---|---|---|
| `EXCLUDE` de ProfessionalSchedules `(professionalId, period)` | GiST | RF7: bloques de un profesional que tocan una fecha |
| `EXCLUDE` I1 de Appointments `(professionalId, period) WHERE reservada` | GiST parcial | RF7: citas vigentes del profesional en una fecha; además garantiza I1 |
| `EXCLUDE` I2 de Appointments `(patientId, period) WHERE reservada` | GiST parcial | Garantiza I2 |
| `UNIQUE (clinicId, identification)` de Patients | B-tree | RF14: buscar paciente por identificación |
| `UNIQUE (clinicId, userId)` de Users | B-tree | RF2: listar usuarios de una clínica |

### Declarados explícitamente
```sql
-- RF6 (citas en conflicto con un bloqueo) y RF7 (restar bloqueos a la disponibilidad)
CREATE INDEX ix_blockades_prof_period      ON Blockades USING gist (professionalId, period);

-- RF8: profesionales que atienden un servicio (el UNIQUE pone professionalId antes que serviceId)
CREATE INDEX ix_spp_clinic_service         ON ServicesPerProfessionals (clinicId, serviceId);

-- RF20 (agenda del día de la clínica) y RF21 (conteo por estado en un rango de fechas)
CREATE INDEX ix_appointments_clinic_start  ON Appointments (clinicId, lower(period));

-- RF20 (agenda del día de un profesional, en todos los estados; el índice del EXCLUDE solo tiene las reservadas)
CREATE INDEX ix_appointments_prof_start    ON Appointments (professionalId, lower(period));

-- RF16: historial de citas de un paciente
CREATE INDEX ix_appointments_patient_start ON Appointments (patientId, lower(period));

-- RF14 / RF18: contactos de un paciente
CREATE INDEX ix_patient_contacts_patient   ON PatientContacts (patientId);

-- RF19: bitácora filtrada por paciente, por usuario o solo por rango de fechas
CREATE INDEX ix_audit_clinic_patient_date  ON auditLogs (clinicId, patientId, createdAt);
CREATE INDEX ix_audit_clinic_user_date     ON auditLogs (clinicId, userId, createdAt);
CREATE INDEX ix_audit_clinic_date          ON auditLogs (clinicId, createdAt);

-- Módulo §9: último registro por clínica al encadenar y recorrido ordenado al verificar la cadena
CREATE INDEX ix_audit_clinic_log           ON auditLogs (clinicId, logId);
```
Los índices sobre `lower(period)` solo se usan si la consulta filtra con la misma expresión, por ejemplo
`WHERE clinicId = $1 AND lower(period) >= $2 AND lower(period) < $3`.

No se crea un índice aparte sobre `ProfessionalSchedules (clinicId, professionalId, period)`: el del `EXCLUDE` ya
cubre `(professionalId, period)` y anteponer `clinicId` no filtra nada más, porque cada profesional pertenece a
una sola clínica. Solo encarecería las escrituras.

### Justificación con `EXPLAIN ANALYZE` sobre los datos semilla

#### 1. Disponibilidad por profesional y día (RF7, I3, I1): `ex_schedules_overlap` y `ex_appointments_professional`
Las dos restricciones `EXCLUDE USING gist` cumplen una doble función: impiden solapamientos al escribir y sirven
como índices espaciales GiST para el operador de solapamiento de rangos (`&&`) al calcular los huecos libres de un
día (`services/agenda/src/availability.js`). Como la consulta solo proyecta `period`, PostgreSQL resuelve ambas
con **Index Only Scan**:

```sql
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT period FROM agenda.professional_schedules
 WHERE professional_id = 6
   AND period && tstzrange('2026-11-16 00:00:00-06', '2026-11-17 00:00:00-06', '[)');
```
```text
Index Only Scan using ex_schedules_overlap on professional_schedules (actual time=3.822..3.824 rows=2.00 loops=1)
  Index Cond: ((professional_id = 6) AND (period && '["2026-11-16 06:00:00+00","2026-11-17 06:00:00+00")'::tstzrange))
  Heap Fetches: 2
  Index Searches: 1
```

```sql
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT period FROM agenda.appointments
 WHERE professional_id = 6
   AND appointment_status_id = 1
   AND period && tstzrange('2026-11-16 00:00:00-06', '2026-11-17 00:00:00-06', '[)');
```
```text
Index Only Scan using ex_appointments_professional on appointments (actual time=0.501..0.503 rows=6.00 loops=1)
  Index Cond: ((professional_id = 6) AND (period && '["2026-11-16 06:00:00+00","2026-11-17 06:00:00+00")'::tstzrange))
  Heap Fetches: 0
  Index Searches: 1
  Buffers: shared hit=1 read=2
```

#### 2. Agenda de la clínica y reportes por rango de fechas (RF20, RF21): `ix_appointments_clinic_start`
Filtra por `clinic_id` y por la expresión funcional `lower(period)`. Sobre las 4 014 citas del seed, lee únicamente
9 bloques del heap en lugar de recorrer toda la tabla:

```sql
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT appointment_id, appointment_status_id, period
  FROM agenda.appointments
 WHERE clinic_id = 1
   AND lower(period) >= '2026-11-01 00:00:00-06'
   AND lower(period) <  '2026-11-08 00:00:00-06';
```
```text
Bitmap Heap Scan on appointments (actual time=0.719..1.887 rows=112.00 loops=1)
  Recheck Cond: ((clinic_id = 1) AND (lower(period) >= '2026-11-01 06:00:00+00'::timestamptz) AND (lower(period) < '2026-11-08 06:00:00+00'::timestamptz))
  Heap Blocks: exact=9
  Buffers: shared hit=1 read=11
  ->  Bitmap Index Scan on ix_appointments_clinic_start (actual time=0.682..0.682 rows=112.00 loops=1)
        Index Cond: ((clinic_id = 1) AND (lower(period) >= '2026-11-01 06:00:00+00'::timestamptz) AND (lower(period) < '2026-11-08 06:00:00+00'::timestamptz))
```

#### 3. Agenda de un profesional en todos los estados (RF20): `ix_appointments_prof_start`
El índice parcial `ex_appointments_professional` solo indexa citas `reservada` (`appointment_status_id = 1`). Para
ver la agenda completa de un profesional incluyendo citas atendidas, ausentes y canceladas (RF20), el planificador
usa `ix_appointments_prof_start`:

```sql
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT appointment_id, appointment_status_id, period
  FROM agenda.appointments
 WHERE professional_id = 6
   AND lower(period) >= '2026-11-01 00:00:00-06'
   AND lower(period) <  '2026-11-08 00:00:00-06';
```
```text
Bitmap Heap Scan on appointments (actual time=0.386..0.394 rows=50.00 loops=1)
  Recheck Cond: ((professional_id = 6) AND (lower(period) >= '2026-11-01 06:00:00+00'::timestamptz) AND (lower(period) < '2026-11-08 06:00:00+00'::timestamptz))
  Heap Blocks: exact=7
  Buffers: shared hit=8 read=2
  ->  Bitmap Index Scan on ix_appointments_prof_start (actual time=0.380..0.380 rows=50.00 loops=1)
        Index Cond: ((professional_id = 6) AND (lower(period) >= '2026-11-01 06:00:00+00'::timestamptz) AND (lower(period) < '2026-11-08 06:00:00+00'::timestamptz))
```

#### 4. Historial de citas de un paciente (RF16): `ix_appointments_patient_start`
Recupera las 15 citas históricas y futuras de un paciente entre las 4 014 filas sin recorrido secuencial:

```sql
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT appointment_id, professional_id, service_id, appointment_status_id, period
  FROM agenda.appointments
 WHERE clinic_id = 1 AND patient_id = 10
 ORDER BY lower(period) DESC;
```
```text
Sort (actual time=1.097..1.097 rows=15.00 loops=1)
  Sort Key: (lower(period)) DESC
  Sort Method: quicksort  Memory: 25kB
  ->  Bitmap Heap Scan on appointments (actual time=0.024..1.064 rows=15.00 loops=1)
        Recheck Cond: (patient_id = 10)
        Filter: (clinic_id = 1)
        Heap Blocks: exact=15
        ->  Bitmap Index Scan on ix_appointments_patient_start (actual time=0.016..0.016 rows=15.00 loops=1)
              Index Cond: (patient_id = 10)
```

#### 5. Contactos de un paciente (RF14, RF18): `ix_patient_contacts_patient`
```sql
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT contact_id, contact_type_id, contact_value
  FROM clinical.patient_contacts
 WHERE clinic_id = 1 AND patient_id = 10 AND is_active;
```
```text
Bitmap Heap Scan on patient_contacts (actual time=0.041..0.042 rows=2.00 loops=1)
  Recheck Cond: (patient_id = 10)
  Filter: (is_active AND (clinic_id = 1))
  Heap Blocks: exact=2
  ->  Bitmap Index Scan on ix_patient_contacts_patient (actual time=0.036..0.036 rows=2.00 loops=1)
        Index Cond: (patient_id = 10)
```

#### 6. Consultas de la bitácora de auditoría (RF19): `ix_audit_clinic_patient_date`, `ix_audit_clinic_user_date`, `ix_audit_clinic_date`
Sobre las 5 331 entradas de `clinical.audit_logs`, cada combinación de filtros de RF19 (por paciente + fechas, por
usuario + fechas o solo por fechas de la clínica) utiliza su índice compuesto específico:

```sql
-- Por paciente y rango de fechas:
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT log_id, user_id, event_type_id, data_object_id, object_id, created_at
  FROM clinical.audit_logs
 WHERE clinic_id = 1 AND patient_id = 10 AND created_at >= now() - interval '30 days'
 ORDER BY created_at DESC;
```
```text
Sort (actual time=0.530..0.531 rows=12.00 loops=1)
  Sort Key: created_at DESC
  ->  Bitmap Heap Scan on audit_logs (actual time=0.463..0.515 rows=12.00 loops=1)
        Recheck Cond: ((clinic_id = 1) AND (patient_id = 10) AND (created_at >= (now() - '30 days'::interval)))
        ->  Bitmap Index Scan on ix_audit_clinic_patient_date (actual time=0.451..0.451 rows=12.00 loops=1)
```

```sql
-- Por usuario y rango de fechas:
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT log_id, patient_id, event_type_id, data_object_id, object_id, created_at
  FROM clinical.audit_logs
 WHERE clinic_id = 1 AND user_id = 4 AND created_at >= now() - interval '30 days'
 ORDER BY created_at DESC;
```
```text
Sort (actual time=1.317..1.342 rows=820.00 loops=1)
  Sort Key: created_at DESC
  ->  Bitmap Heap Scan on audit_logs (actual time=1.045..1.196 rows=820.00 loops=1)
        Recheck Cond: ((clinic_id = 1) AND (user_id = 4) AND (created_at >= (now() - '30 days'::interval)))
        ->  Bitmap Index Scan on ix_audit_clinic_user_date (actual time=1.029..1.029 rows=820.00 loops=1)
```

```sql
-- Solo por clínica y rango de fechas:
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT log_id, user_id, patient_id, event_type_id, created_at
  FROM clinical.audit_logs
 WHERE clinic_id = 1 AND created_at >= now() - interval '7 days'
 ORDER BY created_at DESC;
```
```text
Sort (actual time=0.704..0.720 rows=497.00 loops=1)
  Sort Key: created_at DESC
  ->  Bitmap Heap Scan on audit_logs (actual time=0.566..0.638 rows=497.00 loops=1)
        Recheck Cond: ((clinic_id = 1) AND (created_at >= (now() - '7 days'::interval)))
        ->  Bitmap Index Scan on ix_audit_clinic_date (actual time=0.557..0.557 rows=497.00 loops=1)
```

#### 7. Tablas de catálogo/configuración de una sola página en el seed (`ix_spp_clinic_service`, `ix_blockades_prof_period`, `users_keycloak_sub_key`)
En el seed, `services_per_professionals` (18 filas), `blockades` (4 filas) y `users` (20 filas) caben cada una en
**una sola página de 8 KB** (`Buffers: shared hit=1`). El optimizador de costos de PostgreSQL elige `Seq Scan`
cuando una tabla ocupa 1 página porque un `Index Scan` leería al menos 2 páginas (1 del índice + 1 de la tabla). Al
crecer el número de clínicas y profesionales, o al deshabilitar `enable_seqscan` para verificar la estructura del
índice, PostgreSQL utiliza el índice directamente:

```sql
SET LOCAL enable_seqscan = off;
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT professional_id
  FROM admin.services_per_professionals
 WHERE clinic_id = 1 AND service_id = 1 AND is_active;
```
```text
Index Scan using ix_spp_clinic_service on services_per_professionals (actual time=0.270..0.271 rows=1.00 loops=1)
  Index Cond: ((clinic_id = 1) AND (service_id = 1))
  Filter: is_active
```

==============================================================
|        			   DECISIONES DE DISEÑO           	     |
==============================================================

### Estrategia de multi-tenancy

Se compararon dos estrategias:

| Criterio | Esquema por tenant (un schema de Postgres por clínica) | Columna discriminadora (`clinicId` en un esquema compartido) |
|---|---|---|
| Aislamiento | Fuerte: las tablas de cada clínica están físicamente separadas | Depende de que toda consulta filtre por `clinicId` |
| Alta de clínica (RF1) | Hay que ejecutar DDL en caliente (`CREATE SCHEMA` + todas las tablas); la aplicación necesitaría permiso `CREATE`, lo que choca con el menor privilegio | Es un `INSERT` en `Clinics` |
| Migraciones | Cada cambio de esquema se aplica N veces, una por clínica | Se aplica una vez |
| Consultas globales (admin de plataforma, analítica de la Etapa 2) | Requieren `UNION` sobre todos los schemas | Una consulta normal, agrupando por `clinicId` |
| Riesgo típico | Olvidar fijar el `search_path` de la conexión, con lo que la consulta cae en el schema de otra clínica | Olvidar el `WHERE clinicId = ...` |
| Integridad entre clínicas | Imposible referenciar otra clínica | Se garantiza con FKs compuestas `(clinicId, id)` |
| Escala | El catálogo de Postgres crece con cada clínica | Una sola copia de las tablas; se puede particionar por `clinicId` más adelante |

Se eligió la columna discriminadora. El alta de clínica no requiere DDL ni privilegios elevados, el esquema se
mantiene una sola vez y la Etapa 2 (plataforma distribuida y analítica) parte de tablas únicas.

> La base sí tiene tres schemas (`admin`, `agenda` y `clinical`), pero **son uno por servicio, no uno por
> clínica**. Todas las clínicas comparten las mismas tablas, y el tenant sigue siendo `clinicId`. Ver
> `docs/diseno-servicios.md`, sección 5.

La debilidad de la columna discriminadora, que una consulta olvide el filtro, se mitiga en tres capas:
1. El `clinicId` sale siempre de la identidad (token → `Users.keycloakSub` → `Users.clinicId`), nunca de un parámetro de la petición.
2. Las FKs compuestas hacen imposible, en el motor, que un registro de una clínica apunte a otro de otra clínica.
3. Pruebas automatizadas de fuga que manipulan el identificador de clínica en los parámetros (I5).

Row-Level Security quedaría como una capa adicional sobre esta misma columna; no se implementa en esta etapa.

### Normalización (1FN → 3FN)

- 1FN (valores atómicos, sin grupos repetidos): los contactos van en tablas propias en lugar de columnas
  `telefono1`, `telefono2`; las especialidades y los servicios de un profesional van en tablas puente en lugar de
  listas; cada bloque de horario es una fila, no una columna por día. Un `TSTZRANGE` se considera atómico: es un
  tipo escalar de Postgres que se compara y se indexa como una unidad, igual que una fecha.
- 2FN (sin dependencias parciales de una clave compuesta): todas las tablas usan una PK simple. En las tablas
  puente se revisó la clave natural: en `SpecialtiesPerProfessionals (professionalId, specialtyId)` no hay atributos
  que dependan de solo una parte; en `ServicesPerProfessionals (professionalId, serviceId)` el `clinicId` depende solo
  de `professionalId`, y es una desnormalización deliberada (ver abajo).
- 3FN (sin dependencias transitivas):
  - La especialidad dejó de estar en `Users` y en una tabla puente a la vez; vive solo en `SpecialtiesPerProfessionals`.
  - La zona horaria pasó de `States` a `Clinics`, que es de quien depende (RF1).
  - `Professionals` no repite la clínica: la toma de `Users`.
  - `ClinicalNotes` no repite el profesional: lo toma de la cita.
  - Los nombres de estados, géneros, tipos de contacto y roles viven en catálogos, no repetidos como texto en cada fila.
  - El servicio de una cita es una FK directa (relación 1 a N) en lugar de una tabla `ServicesPerAppointments`.

### Desnormalizaciones deliberadas

1. Regla del `clinicId`. Se guarda `clinicId` en toda tabla que la API consulta o modifica por su propio id
   (`ProfessionalSchedules`, `Blockades`, `PatientContacts`, `ProfessionalContacts`, `Appointments`, `ClinicalNotes`,
   `auditLogs`), aunque se pueda derivar del padre. Es la columna discriminadora: cada consulta filtra por ella sin
   joins, y las FKs compuestas la usan para impedir referencias entre clínicas. Las tablas que solo se leen a través
   de su padre (`SpecialtiesPerProfessionals`, `Professionals`) no la llevan.
2. `ServicesPerProfessionals.clinicId`. Además de lo anterior, es la columna que comparten las dos FKs
   compuestas, lo que obliga a que profesional y servicio sean de la misma clínica.
3. Fin de la cita (`upper(Appointments.period)`). Se puede derivar de `serviceId` + inicio. Se guarda porque
   (a) la restricción `EXCLUDE` solo puede usar columnas de la propia fila, no consultar `Services`; y (b) la cita
   conserva la duración con la que se reservó aunque el servicio cambie después su duración.
4. `Professionals.roleId`. Siempre vale 4; existe solo para que la FK `(userId, roleId)` garantice que el
   usuario tenga el rol `professional`.

### Concurrencia y nivel de aislamiento

Pregunta rectora: dos recepcionistas reservan el último espacio exactamente al mismo tiempo.

Se usa READ COMMITTED. Es el nivel por defecto de Postgres, pero no se deja a ese valor por omisión: toda
transacción de la API pasa por `withTransaction` (`packages/common/src/db.js`), que abre con
`BEGIN ISOLATION LEVEL READ COMMITTED` y luego hace `SET LOCAL ROLE` al rol de base de la petición. El proyecto
no usa ORM, así que no hay otra capa que pueda cambiar el nivel. Es suficiente porque la exclusión no depende
del nivel de aislamiento sino de la restricción `EXCLUDE`:

1. Las dos transacciones intentan insertar una cita del mismo profesional con periodos que se solapan.
2. La primera inserta y deja su fila en el índice del `EXCLUDE`, todavía sin confirmar.
3. La segunda, al insertar, encuentra esa fila en conflicto y espera a que la primera termine.
4. Si la primera confirma, la segunda falla con `23P01` (`exclusion_violation`) y la API responde 409 espacio ya
   tomado. Si la primera hace rollback, la segunda continúa y gana.

Siempre hay exactamente una ganadora, y no existe una ventana en la que ambas "vean libre" el espacio y ambas inserten.

Alternativas consideradas:
- Validar con un `SELECT` antes del `INSERT` en el backend: no funciona; las dos transacciones pueden leer
  "libre" al mismo tiempo y ambas insertan.
- SERIALIZABLE: también evita la doble reserva, pero aborta transacciones con `40001` (incluso falsos positivos),
  obliga a reintentar y afecta a todas las transacciones del sistema.
- `SELECT ... FOR UPDATE` sobre el profesional: funciona, pero depende de que todo camino del código recuerde
  bloquear, y serializa todas las reservas del profesional aunque no se solapen.

Reprogramación (RF10): `UPDATE` de la original a `reprogramada` y luego `INSERT` de la nueva, en la misma
transacción. Si el `INSERT` falla, el rollback deja la original intacta como `reservada`.

Reservas simultáneas sobre el mismo espacio: el trigger de I3 (`appointments_check_agenda`) bloquea los bloques de
horario que usa la cita con `FOR NO KEY UPDATE` hasta el COMMIT. Por eso las reservas del mismo profesional sobre el
mismo bloque **hacen fila**: la primera confirma, y cada una de las siguientes encuentra a la ganadora ya confirmada y
recibe el `23P01` de inmediato (409). El candado solo ordena; la garantía de una sola ganadora sigue siendo el
`EXCLUDE`, y la prueba de carrera lo comprueba: sin la restricción, los diez clientes obtienen su reserva.
- **Por qué hace falta.** Con inserciones normales, PostgreSQL revisa una restricción `EXCLUDE` así: cada transacción
  inserta su fila en el índice y espera a las otras que siguen en curso. Diez reservas a la vez se esperaban en ciclo;
  PostgreSQL rompía los ciclos de a uno por segundo (`deadlock_timeout`), y con diez se agotaban los reintentos y la
  API respondía 500 en lugar de 409. Lo encontró la prueba de carrera de diez clientes, repetida muchas veces el
  2026-11-12. Con la fila, esa prueba tarda unos 50 ms.
- **Lo que se sacrifica.** Dos reservas del mismo profesional en el mismo bloque, aunque no se solapen, se ejecutan
  una después de la otra durante unos milisegundos. Las de profesionales distintos siguen en paralelo.
- **Por qué en el trigger y no en la API.** Cubre todos los caminos (reservar y reprogramar) sin depender de que el
  código recuerde bloquear, que es la debilidad de la alternativa `SELECT ... FOR UPDATE` de arriba.

Deadlock: puede ocurrir si dos reprogramaciones cruzan espacios (A se mueve al espacio de B y B al de A). Postgres
lo detecta y aborta una con `40P01`. `withTransaction` repite la transacción abortada completa, hasta 5 intentos y
con una espera al azar entre uno y otro, para que las repeticiones no vuelvan a chocar al mismo tiempo; para la otra
transacción el deadlock no existe. Como la transacción puede repetirse, dentro de ella
solo va trabajo sobre la base: lo externo, como invalidar la caché de Redis, se hace después del COMMIT.
En ese cruce ninguna de las dos puede ganar, porque cada una necesita el espacio que la otra sigue ocupando: las
dos responden 409 y las dos citas originales quedan reservadas. Lo comprueba una prueba automatizada
(`tests/integration/appointment-reschedule.test.js`); sin el reintento, la transacción abortada respondía 500.

I7: como el `EXCLUDE` solo considera las citas `reservada`, al confirmar una cancelación o reprogramación el
espacio queda libre para la siguiente consulta.

### Roles de base de datos (menor privilegio)

| Rol de BD | Tipo | Uso |
|---|---|---|
| `mc_owner` | LOGIN | Dueño del esquema. Solo ejecuta `schema.sql` y el seed. La aplicación nunca lo usa: el dueño puede desactivar triggers y el superusuario ignora los permisos, lo que anularía la protección de la bitácora. |
| `mc_admin_svc`, `mc_agenda_svc`, `mc_clinical_svc` | LOGIN, sin privilegios propios | Un usuario de conexión por servicio, con su `CONNECTION LIMIT` (20, 40 y 20). En cada transacción hace `SET LOCAL ROLE` al rol que trae el token. `mc_admin_svc` puede usar los cuatro roles siguientes; `mc_agenda_svc` y `mc_clinical_svc`, todos menos `mc_platform`. Ver `docs/diseno-servicios.md`, sección 4. |
| `mc_platform`, `mc_clinic_admin`, `mc_reception`, `mc_professional` | NOLOGIN | Llevan los permisos de la tabla siguiente. |

Permisos (S = SELECT, I = INSERT, U = UPDATE, D = DELETE; — = ninguno):

| Tabla | mc_platform | mc_clinic_admin | mc_reception | mc_professional |
|---|---|---|---|---|
| Clinics | S I U | S | S | S |
| Users | S I | S I U | S | S |
| Catálogos (Roles, Specialties, Genders, ContactTypes, AppointmentStatuses...) | S | S | S | S |
| Professionals, SpecialtiesPerProfessionals, ServicesPerProfessionals | — | S I U D | S | S |
| Services | — | S I U | S | S |
| ProfessionalSchedules, Blockades | — | S I U D | S | S I U D |
| Patients, PatientContacts | — | S I U | S I U | S |
| ProfessionalContacts | — | S I U D | S | S |
| Appointments | — | S I U (columnas) | S I U (columnas) | S U (columnas) |
| ClinicalNotes | — | — | — | S I U |
| auditLogs | — | S I | I | I |

En Appointments, el `UPDATE` es solo sobre las columnas `appointmentStatusId`, `cancelReason`, `cancelledBy`, `cancelledAt`, `updatedAt` y
`updatedBy` (`GRANT UPDATE (columnas) ON Appointments`). Así nadie puede cambiar `period` ni `serviceId` (I4).

Las restricciones finas de la matriz ("solo los propios horarios", "solo notas de citas propias") las aplica el
backend filtrando por el usuario del token; los roles de BD garantizan la parte gruesa: por ejemplo, recepción no
puede leer notas clínicas aunque el backend tenga un error.

### Limitaciones
- Una misma persona en dos clínicas se registra como dos usuarios distintos, con dos cuentas de Keycloak(`keycloakSub` es UNIQUE). Es coherente con RF2, que dice que un usuario pertenece a exactamente una clínica, y con el aislamiento: ninguna clínica ve la agenda de la otra, por lo que el sistema no detecta si esa persona tiene citas solapadas en las dos.
- Los horarios se cargan por semana. Si no se cargan los bloques de una semana, ese profesional no tiene disponibilidad esa semana.
