"""Quién cobra una deuda: el proveedor registrado cuyo RUC coincide con el del emisor que la
revisión con IA leyó del documento o, si no hay, ese emisor tal como se leyó."""

import re
from dataclasses import dataclass

from app.reglas.dominio.titulares import clave_nombre


@dataclass(frozen=True)
class Entidad:
    """Quien cobra la deuda. `clave` la identifica aunque su nombre se lea distinto en cada
    documento: el RUC si se leyó, o el nombre sin tildes, mayúsculas ni signos."""

    clave: str
    nombre: str
    ruc: str | None = None
    proveedor: bool = False

    @classmethod
    def leida(cls, nombre: str | None, ruc: str | None) -> "Entidad | None":
        """La entidad según lo leído del documento; ninguna si no se leyó ni nombre ni RUC."""
        nombre = " ".join((nombre or "").split())
        ruc = re.sub(r"\D", "", ruc or "") or None
        if ruc:
            return cls(f"ruc:{ruc}", nombre or f"RUC {ruc}", ruc)
        clave = clave_nombre(nombre)
        return cls(f"nombre:{clave}", nombre) if clave else None
