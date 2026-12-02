"""Inyección de fallas controladas, para probar la recuperación (CA4).

Un job llama a punto_de_falla("extraccion.antes_manifiesto") en los lugares donde una caída es interesante. Solo
falla si el contenedor lo permite explícitamente (MEDICITAS_PERMITIR_FALLAS=1) Y se pidió esa falla exacta
(MEDICITAS_FALLA=<nombre>). Así una variable olvidada en producción no rompe nada: hacen falta las dos.
"""

from __future__ import annotations

import os


class FallaInyectada(RuntimeError):
    """Falla provocada a propósito en un punto conocido del proceso."""


def punto_de_falla(nombre: str) -> None:
    if os.environ.get("MEDICITAS_PERMITIR_FALLAS") == "1" and os.environ.get("MEDICITAS_FALLA") == nombre:
        raise FallaInyectada(f"falla inyectada en '{nombre}'")
