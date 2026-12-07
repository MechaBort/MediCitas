"""Generador reproducible de lotes crudos sintéticos para el experimento de rendimiento (Etapa 12, E2-12, CA8).

Produce 4 directorios JSONL que siguen exactamente el contrato de la Etapa 4 (`medicitas_olap.esquemas.ENTIDADES`),
sin ningún campo de PII:
  - `lote_0_inicial/`: dimensiones completas y citas base distribuidas en N meses;
  - `lote_1_inc/`: cambios de estado (version=2) y duplicados exactos;
  - `lote_2_inc/`: reprogramaciones (original a `reprogramada` + cita nueva con `cita_origen_id`) y duplicados;
  - `lote_3_inc/`: cancelaciones/desenlaces tardíos y duplicados.

Con `--inyectar`, registra los 4 lotes en `ctl` mediante `inyeccion.inyectar_lote(..., modo="perf")` sobre el
entorno `perf` (`wh_perf`), sin tocar el OLTP ni contaminar el warehouse principal.
"""

from __future__ import annotations

import argparse
import calendar
import json
import os
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

ESPECIALIDADES = (
    (801, "Medicina general", "Consulta general", 30),
    (802, "Pediatría", "Control pediátrico", 30),
    (803, "Cardiología", "Valoración cardiológica", 40),
    (804, "Dermatología", "Consulta dermatológica", 20),
)
ZONAS = ("America/Costa_Rica", "America/Bogota")
ESTADOS_BASE = ("reservada", "atendida", "atendida", "atendida", "ausente", "cancelada")


def _ts(dt: datetime) -> str:
    """ISO-8601 UTC con microsegundos, idéntico a FORMATO_TIMESTAMP de esquemas.py."""
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f+00:00")


def _escribir_jsonl(ruta: Path, registros: list[dict]) -> int:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with open(ruta, "w", encoding="utf-8", newline="\n") as f:
        for reg in registros:
            f.write(json.dumps(reg, ensure_ascii=False, separators=(",", ":")))
            f.write("\n")
    return len(registros)


def _sumar_meses(anio: int, mes: int, offset: int) -> tuple[int, int]:
    total = (anio * 12 + (mes - 1)) + offset
    return total // 12, (total % 12) + 1


def generar_lotes(
    salida: Path | str,
    *,
    semilla: int = 42,
    clinicas: int = 5,
    profesionales_por_clinica: int = 12,
    meses: int = 36,
    citas_por_dia_profesional: int = 10,
    dias_por_mes: int = 20,
    anio_inicio: int = 2023,
    mes_inicio: int = 1,
) -> list[Path]:
    """Genera 1 lote inicial y 3 lotes incrementales deterministas en `salida`. Devuelve sus rutas en orden."""
    rng = random.Random(semilla)
    raiz = Path(salida)
    raiz.mkdir(parents=True, exist_ok=True)

    base_ts = datetime(anio_inicio, mes_inicio, 1, 6, 0, 0, tzinfo=timezone.utc)
    dims_clinicas: list[dict] = []
    dims_servicios: list[dict] = []
    dims_profesionales: list[dict] = []

    servicios_por_clinica: dict[int, list[int]] = {}
    profs_por_clinica: dict[int, list[int]] = {}

    servicio_seq = 80001
    prof_seq = 81001
    for c_idx in range(1, clinicas + 1):
        clinica_id = 8000 + c_idx
        codigo = f"PERF-{c_idx:02d}"
        zona = ZONAS[(c_idx - 1) % len(ZONAS)]
        dims_clinicas.append({
            "clinica_id": clinica_id,
            "codigo": codigo,
            "nombre": f"Clínica Rendimiento {c_idx:02d}",
            "zona_horaria": zona,
            "activa": True,
            "actualizada_en": _ts(base_ts),
        })

        s_ids = []
        for esp_id, esp_nombre, srv_nombre, dur in ESPECIALIDADES:
            dims_servicios.append({
                "servicio_id": servicio_seq,
                "clinica_id": clinica_id,
                "nombre": srv_nombre,
                "duracion_min": dur,
                "especialidad_id": esp_id,
                "especialidad": esp_nombre,
                "activo": True,
                "actualizada_en": _ts(base_ts),
            })
            s_ids.append(servicio_seq)
            servicio_seq += 1
        servicios_por_clinica[clinica_id] = s_ids

        p_ids = []
        for p_idx in range(1, profesionales_por_clinica + 1):
            esp_principal = ESPECIALIDADES[(p_idx - 1) % len(ESPECIALIDADES)][1]
            dims_profesionales.append({
                "profesional_id": prof_seq,
                "clinica_id": clinica_id,
                "nombre_mostrado": f"Dr. Perf {c_idx:02d}-{p_idx:02d}",
                "especialidades": esp_principal,
                "activo": True,
                "cambio_en": _ts(base_ts),
            })
            p_ids.append(prof_seq)
            prof_seq += 1
        profs_por_clinica[clinica_id] = p_ids

    # --- Lote 0: carga inicial ---
    dir_0 = raiz / "lote_0_inicial"
    _escribir_jsonl(dir_0 / "clinicas.jsonl", dims_clinicas)
    _escribir_jsonl(dir_0 / "servicios.jsonl", dims_servicios)
    _escribir_jsonl(dir_0 / "profesionales.jsonl", dims_profesionales)

    cita_seq = 8000001
    change_seq = 1
    muestra_reservadas: list[dict] = []
    muestra_duplicados: list[dict] = []

    citas_0_path = dir_0 / "citas.jsonl"
    with open(citas_0_path, "w", encoding="utf-8", newline="\n") as f_citas:
        for m_offset in range(meses):
            anio, mes = _sumar_meses(anio_inicio, mes_inicio, m_offset)
            max_dia = calendar.monthrange(anio, mes)[1]
            dias = min(dias_por_mes, max_dia)
            for c_idx in range(1, clinicas + 1):
                clinica_id = 8000 + c_idx
                s_ids = servicios_por_clinica[clinica_id]
                p_ids = profs_por_clinica[clinica_id]
                for dia in range(1, dias + 1):
                    for prof_id in p_ids:
                        for slot in range(citas_por_dia_profesional):
                            hora = 8 + (slot % 9)
                            minuto = 30 if (slot >= 9) else 0
                            inicio = datetime(anio, mes, dia, hora, minuto, 0, tzinfo=timezone.utc)
                            fin = inicio + timedelta(minutes=30)
                            anticipacion_h = rng.randint(12, 240)
                            creada = inicio - timedelta(hours=anticipacion_h)
                            estado = rng.choice(ESTADOS_BASE)
                            cancelada_en = _ts(creada + timedelta(hours=4)) if estado == "cancelada" else None
                            actualizada = inicio + timedelta(hours=1) if estado != "reservada" else creada
                            reg = {
                                "clinica_id": clinica_id,
                                "cita_id": cita_seq,
                                "profesional_id": prof_id,
                                "servicio_id": s_ids[slot % len(s_ids)],
                                "estado": estado,
                                "atencion_inicio": _ts(inicio),
                                "atencion_fin": _ts(fin),
                                "creada_en": _ts(creada),
                                "cancelada_en": cancelada_en,
                                "cita_origen_id": None,
                                "actualizada_en": _ts(actualizada),
                                "version": 1,
                                "change_seq": change_seq,
                            }
                            f_citas.write(json.dumps(reg, ensure_ascii=False, separators=(",", ":")))
                            f_citas.write("\n")

                            # Conservar muestras acotadas para generar los 3 lotes incrementales sin llenar RAM.
                            if estado == "reservada" and len(muestra_reservadas) < 1500:
                                muestra_reservadas.append(reg)
                            elif len(muestra_duplicados) < 300 and (cita_seq % 17 == 0):
                                muestra_duplicados.append(reg)

                            cita_seq += 1
                            change_seq += 1

    # Garantizar al menos un conjunto mínimo para los 3 incrementales incluso con parámetros diminutos.
    if not muestra_duplicados and muestra_reservadas:
        muestra_duplicados.append(muestra_reservadas[0])

    # --- Lote 1: desenlaces y cancelaciones (version=2) + duplicados ---
    dir_1 = raiz / "lote_1_inc"
    tercio = max(1, len(muestra_reservadas) // 3)
    bloque_1 = muestra_reservadas[:tercio]
    bloque_2 = muestra_reservadas[tercio : 2 * tercio]
    bloque_3 = muestra_reservadas[2 * tercio :]

    citas_1: list[dict] = []
    for reg in bloque_1:
        nuevo_estado = rng.choice(("atendida", "ausente", "cancelada"))
        upd = dict(reg)
        upd["estado"] = nuevo_estado
        upd["version"] = reg["version"] + 1
        upd["change_seq"] = change_seq
        upd["actualizada_en"] = _ts(datetime.fromisoformat(reg["atencion_inicio"]) + timedelta(hours=2))
        upd["cancelada_en"] = upd["actualizada_en"] if nuevo_estado == "cancelada" else None
        citas_1.append(upd)
        change_seq += 1
    citas_1.extend(muestra_duplicados[: max(1, len(muestra_duplicados) // 3)])
    _escribir_jsonl(dir_1 / "citas.jsonl", citas_1)

    # --- Lote 2: reprogramaciones (original -> reprogramada + nueva con cita_origen_id) + duplicados ---
    dir_2 = raiz / "lote_2_inc"
    citas_2: list[dict] = []
    for reg in (bloque_2 or muestra_reservadas[:1]):
        orig_upd = dict(reg)
        orig_upd["estado"] = "reprogramada"
        orig_upd["version"] = reg["version"] + 1
        orig_upd["change_seq"] = change_seq
        orig_upd["actualizada_en"] = _ts(datetime.fromisoformat(reg["creada_en"]) + timedelta(hours=6))
        orig_upd["cancelada_en"] = None
        citas_2.append(orig_upd)
        change_seq += 1

        nuevo_inicio = datetime.fromisoformat(reg["atencion_inicio"]) + timedelta(days=2)
        nueva = {
            "clinica_id": reg["clinica_id"],
            "cita_id": cita_seq,
            "profesional_id": reg["profesional_id"],
            "servicio_id": reg["servicio_id"],
            "estado": "atendida",
            "atencion_inicio": _ts(nuevo_inicio),
            "atencion_fin": _ts(nuevo_inicio + timedelta(minutes=30)),
            "creada_en": orig_upd["actualizada_en"],
            "cancelada_en": None,
            "cita_origen_id": reg["cita_id"],
            "actualizada_en": _ts(nuevo_inicio + timedelta(hours=1)),
            "version": 1,
            "change_seq": change_seq,
        }
        citas_2.append(nueva)
        cita_seq += 1
        change_seq += 1
    citas_2.extend(muestra_duplicados[: max(1, len(muestra_duplicados) // 3)])
    _escribir_jsonl(dir_2 / "citas.jsonl", citas_2)

    # --- Lote 3: cambios tardíos + duplicados ---
    dir_3 = raiz / "lote_3_inc"
    citas_3: list[dict] = []
    for reg in (bloque_3 or muestra_reservadas[:1]):
        upd = dict(reg)
        upd["estado"] = "cancelada"
        upd["version"] = reg["version"] + 1
        upd["change_seq"] = change_seq
        upd["actualizada_en"] = _ts(datetime.fromisoformat(reg["atencion_inicio"]) - timedelta(hours=2))
        upd["cancelada_en"] = upd["actualizada_en"]
        citas_3.append(upd)
        change_seq += 1
    citas_3.extend(muestra_duplicados[: max(1, len(muestra_duplicados) // 3)])
    _escribir_jsonl(dir_3 / "citas.jsonl", citas_3)

    return [dir_0, dir_1, dir_2, dir_3]


def main() -> None:
    parser = argparse.ArgumentParser(description="Generador de lotes sintéticos para el experimento de rendimiento (Etapa 12).")
    parser.add_argument("--semilla", type=int, default=42)
    parser.add_argument("--clinicas", type=int, default=5)
    parser.add_argument("--profesionales-por-clinica", type=int, default=12)
    parser.add_argument("--meses", type=int, default=36)
    parser.add_argument("--citas-por-dia-profesional", type=int, default=10)
    parser.add_argument("--dias-por-mes", type=int, default=20)
    parser.add_argument("--salida", default="/data/medicitas/bench/lotes_sinteticos")
    parser.add_argument("--inyectar", action="store_true", help="Inyecta los 4 lotes en el entorno perf (wh_perf).")
    parser.add_argument("--run-id", default="perf-gen")
    args = parser.parse_args()

    lotes = generar_lotes(
        args.salida,
        semilla=args.semilla,
        clinicas=args.clinicas,
        profesionales_por_clinica=args.profesionales_por_clinica,
        meses=args.meses,
        citas_por_dia_profesional=args.citas_por_dia_profesional,
        dias_por_mes=args.dias_por_mes,
    )
    print(f"generador: 4 lotes escritos en {args.salida} (semilla={args.semilla})")

    if args.inyectar:
        from medicitas_olap import config, ctl, inyeccion

        entorno = config.ENTORNOS["perf"]
        control = ctl.Control(os.environ["OLAP_CTL_DSN"])
        for idx, carpeta in enumerate(lotes):
            lote_id = inyeccion.inyectar_lote(carpeta, control, f"{args.run_id}-{idx}", entorno.raw, modo="perf")
            print(f"generador: inyectado {carpeta.name} -> lote {lote_id} (perf)")


if __name__ == "__main__":
    main()
