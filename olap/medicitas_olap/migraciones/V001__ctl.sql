-- =============================================================================
-- Base de control del ETL (olap-db, base medicitas_ctl).
--
-- Guarda el ESTADO del proceso, no datos del warehouse: punto de control de la extracción, lotes crudos,
-- publicaciones y métricas por corrida. Vive en PostgreSQL porque avanzar el punto de control y marcar un lote como
-- listo debe ser atómico (una transacción); un archivo en el volumen no da esa garantía.
--
-- Las tablas se crean sin esquema explícito: el runner (medicitas_olap.ctl.migrar) fija search_path al esquema
-- de control ("ctl" en producción; uno temporal en las pruebas).
-- =============================================================================

-- Punto de control de la extracción: hasta qué change_seq ya hay un lote crudo completo y validado.
-- Solo avanza junto con el paso del lote a LISTO (E2-2: "solo avanzar el punto de control después de persistir y
-- validar el lote").
CREATE TABLE checkpoint (
    fuente             TEXT PRIMARY KEY,                 -- 'citas'
    ultimo_change_seq  BIGINT NOT NULL CHECK (ultimo_change_seq >= 0),
    lote_id            BIGINT,                           -- lote que lo dejó en ese valor
    actualizado_en     TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Un lote crudo por extracción (E2-3). Ventana (desde_seq, hasta_seq]: excluye el inicio, incluye el fin.
CREATE TABLE lote (
    lote_id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    modo             TEXT NOT NULL CHECK (modo IN ('inicial', 'incremental', 'inyeccion', 'perf')),
    desde_seq        BIGINT NOT NULL CHECK (desde_seq >= 0),
    hasta_seq        BIGINT,                           -- se conoce al registrar el corte
    corte_en         TIMESTAMPTZ,
    estado           TEXT NOT NULL DEFAULT 'EXTRAYENDO'
                     CHECK (estado IN ('EXTRAYENDO', 'LISTO', 'DESCARTADO')),
    ruta             TEXT,                             -- directorio del lote en la zona raw
    filas            JSONB,                            -- filas por entidad, según el manifiesto
    motivo_descarte  TEXT,
    run_id           TEXT,                             -- corrida de Airflow que lo produjo
    creado_en        TIMESTAMPTZ NOT NULL DEFAULT now(),
    validado_en      TIMESTAMPTZ,
    aplicado_en_pub  BIGINT,                           -- publicación que lo llevó al warehouse
    CONSTRAINT ck_lote_ventana CHECK (hasta_seq IS NULL OR hasta_seq >= desde_seq),
    CONSTRAINT ck_lote_listo_completo CHECK (estado <> 'LISTO' OR (hasta_seq IS NOT NULL AND ruta IS NOT NULL))
);
CREATE INDEX ix_lote_pendientes ON lote (lote_id) WHERE estado = 'LISTO' AND aplicado_en_pub IS NULL;

-- Publicación al warehouse (Etapa 8): estado propio, separado del de la extracción, para reintentar lotes pendientes.
CREATE TABLE publicacion (
    publicacion_id  BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id          TEXT,
    lotes           BIGINT[] NOT NULL DEFAULT '{}',
    estado          TEXT NOT NULL DEFAULT 'PREPARANDO'
                    CHECK (estado IN ('PREPARANDO', 'PREPARADA', 'PUBLICANDO', 'COMPLETADA', 'REVERTIDA', 'FALLIDA')),
    creada_en       TIMESTAMPTZ NOT NULL DEFAULT now(),
    actualizada_en  TIMESTAMPTZ NOT NULL DEFAULT now(),
    completada_en   TIMESTAMPTZ
);
-- Como mucho una publicación en curso a la vez.
CREATE UNIQUE INDEX ux_publicacion_en_curso ON publicacion ((true)) WHERE estado IN ('PREPARANDO', 'PREPARADA', 'PUBLICANDO');

-- Registro de particiones pendientes y completadas de cada publicación (E2-8).
CREATE TABLE publicacion_particion (
    publicacion_id      BIGINT NOT NULL REFERENCES publicacion,
    tabla               TEXT NOT NULL,
    particion           TEXT NOT NULL,                 -- '' para tablas sin particiones (dimensiones)
    ubicacion_anterior  TEXT,                          -- para revertir
    ubicacion_nueva     TEXT NOT NULL,
    filas               BIGINT,
    estado              TEXT NOT NULL DEFAULT 'PENDIENTE'
                        CHECK (estado IN ('PENDIENTE', 'MOVIDA', 'APLICADA', 'VERIFICADA')),
    actualizada_en      TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (publicacion_id, tabla, particion)
);

-- Una fila por corrida del DAG (E2-6).
CREATE TABLE ejecucion (
    run_id     TEXT PRIMARY KEY,
    modo       TEXT,
    estado     TEXT NOT NULL CHECK (estado IN ('EN_CURSO', 'EXITOSA', 'FALLIDA')),
    inicio     TIMESTAMPTZ NOT NULL DEFAULT now(),
    fin        TIMESTAMPTZ
);

-- Cantidades y tiempos por tarea e intento (E2-6: "registrar cantidades leídas, válidas, rechazadas y aplicadas,
-- tiempos y estado por ejecución"). Sin FK a ejecucion: un job puede correr fuera de Airflow (pruebas, reproceso).
CREATE TABLE metrica_tarea (
    run_id      TEXT NOT NULL,
    tarea       TEXT NOT NULL,
    intento     INT NOT NULL DEFAULT 1,
    leidos      BIGINT NOT NULL DEFAULT 0,
    aplicados   BIGINT NOT NULL DEFAULT 0,
    sin_cambio  BIGINT NOT NULL DEFAULT 0,
    duplicados  BIGINT NOT NULL DEFAULT 0,
    obsoletos   BIGINT NOT NULL DEFAULT 0,
    conflictos  BIGINT NOT NULL DEFAULT 0,
    cuarentena  BIGINT NOT NULL DEFAULT 0,
    inferidos   BIGINT NOT NULL DEFAULT 0,
    inicio      TIMESTAMPTZ NOT NULL,
    fin         TIMESTAMPTZ NOT NULL,
    estado      TEXT NOT NULL CHECK (estado IN ('EXITOSA', 'FALLIDA')),
    detalle     TEXT,
    PRIMARY KEY (run_id, tarea, intento)
);
