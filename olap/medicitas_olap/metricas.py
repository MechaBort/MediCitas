"""Conteos de una tarea del ETL (E2-6) y su invariante.

Todo registro leído termina exactamente en un destino: se aplicó, no cambiaba nada, era un duplicado, era una versión
obsoleta, perdió un conflicto de versión o fue a cuarentena. Si la suma no cierra, se perdió un registro sin rastro,
justo lo que el enunciado prohíbe ("descartarlos sin dejar rastro impide explicar las diferencias").
"""

from __future__ import annotations

from dataclasses import asdict, dataclass


class ConteosInconsistentes(ValueError):
    """Los destinos no suman lo leído: hay registros sin explicar."""


@dataclass(frozen=True)
class Conteos:
    leidos: int = 0
    aplicados: int = 0
    sin_cambio: int = 0
    duplicados: int = 0
    obsoletos: int = 0
    conflictos: int = 0
    cuarentena: int = 0
    # Referencias a dimensiones todavía desconocidas (miembro inferido). No es un destino: esas filas sí se aplican.
    inferidos: int = 0

    def verificar(self) -> Conteos:
        destinos = self.aplicados + self.sin_cambio + self.duplicados + self.obsoletos + self.conflictos + self.cuarentena
        if destinos != self.leidos:
            raise ConteosInconsistentes(f"leídos={self.leidos} pero los destinos suman {destinos}: {asdict(self)}")
        return self
