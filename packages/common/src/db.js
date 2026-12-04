import pg from 'pg';

// node-postgres toma la conexión de las variables estándar PGHOST, PGPORT,
// PGDATABASE, PGUSER y PGPASSWORD que define docker-compose.yml.
export const pool = new pg.Pool({ max: 10 });

// Un cliente inactivo puede perder la conexión (p. ej. si se reinicia postgres);
// sin este manejador el error tumbaría el proceso.
pool.on('error', (err) => {
  console.error('Error en una conexión inactiva del pool', err);
});

// Roles de base de datos con los que puede trabajar una petición (ver db/sql/02-grants.sql).
// SET ROLE no acepta parámetros ($1), así que el nombre se valida contra esta lista antes
// de ponerlo en el SQL: a esa sentencia nunca llega texto que venga del cliente.
const DB_ROLES = new Set(['mc_platform', 'mc_clinic_admin', 'mc_reception', 'mc_professional']);

// Perfiles a los que el usuario de conexión de este servicio puede cambiar con SET LOCAL ROLE
// (mc_admin_svc: los cuatro; mc_agenda_svc y mc_clinical_svc: todos menos mc_platform).
// No se escriben aquí: se le preguntan a la base, que los define en db/init/00-init.sh, así
// la lista vive en un solo lugar. Se consulta una vez y se guarda; si la consulta falla, se
// vuelve a intentar en la siguiente petición.
let servedRoles;
export function servedDbRoles() {
  servedRoles ??= pool
    .query(
      `SELECT rolname FROM pg_roles
        WHERE rolname = ANY ($1) AND pg_has_role(current_user, oid, 'SET')`,
      [[...DB_ROLES]],
    )
    .then((result) => new Set(result.rows.map((row) => row.rolname)))
    .catch((err) => {
      servedRoles = undefined;
      throw err;
    });
  return servedRoles;
}

const DEADLOCK = '40P01';
const MAX_ATTEMPTS = 5;

// Espera antes de repetir una transacción abortada por deadlock: un tiempo al azar entre 0 y 20 ms × 2^intento
// (hasta 40, 80, 160 y 320 ms). Si las abortadas se repitieran de inmediato, volverían a chocar entre sí al mismo
// tiempo: con diez reservas simultáneas al mismo espacio se agotaban los intentos y la API respondía 500 en lugar de
// 409. Al repartirlas en el tiempo, cada repetición encuentra a la ganadora ya confirmada y recibe el 23P01 de la
// restricción EXCLUDE.
const backoff = (attempt) => new Promise((resolve) => setTimeout(resolve, Math.random() * 20 * 2 ** attempt));

// Ejecuta fn(client) dentro de una transacción con el rol de base indicado y devuelve
// lo que fn devuelva. Si fn lanza un error, se hace ROLLBACK y el error sigue hacia arriba.
//
// - El nivel de aislamiento se fija explícito en READ COMMITTED en lugar de depender del
//   valor por omisión (ver "Concurrencia y nivel de aislamiento" en docs/diseno-base-datos.md).
// - SET LOCAL ROLE dura solo hasta el COMMIT o ROLLBACK: la conexión vuelve al pool como
//   el usuario del servicio, sin permisos, y la siguiente petición no hereda el rol de esta.
// - Si Postgres aborta la transacción por un deadlock, se repite completa, hasta 5 intentos y con una espera al azar
//   entre uno y otro. Por eso fn no debe tener efectos fuera de la base (invalidar la caché, por ejemplo, va después).
//   Los deadlocks aparecen sobre todo al revisar las restricciones EXCLUDE con inserciones simultáneas: cada una
//   inserta su fila en el índice y espera a las otras que siguen en curso, y dos que se esperan entre sí se bloquean.
export async function withTransaction(dbRole, fn) {
  if (!DB_ROLES.has(dbRole)) {
    throw new Error(`Rol de base de datos no permitido: ${dbRole}`);
  }

  for (let attempt = 1; ; attempt++) {
    const client = await pool.connect();
    try {
      await client.query('BEGIN ISOLATION LEVEL READ COMMITTED');
      await client.query(`SET LOCAL ROLE ${dbRole}`);
      const result = await fn(client);
      await client.query('COMMIT');
      client.release();
      return result;
    } catch (err) {
      // Una conexión que ni siquiera puede hacer ROLLBACK está rota: se descarta en vez
      // de devolverla al pool.
      const broken = await client.query('ROLLBACK').then(() => false, () => true);
      client.release(broken);

      if (err.code === DEADLOCK && attempt < MAX_ATTEMPTS) {
        console.warn(`Deadlock detectado; reintento ${attempt + 1} de ${MAX_ATTEMPTS}`);
        await backoff(attempt);
        continue;
      }
      throw err;
    }
  }
}
