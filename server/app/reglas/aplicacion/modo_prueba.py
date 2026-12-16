"""El modo prueba del espacio, para una demostración: apaga verificaciones que se volverán a
encender. Mientras está activo:

- una transferencia a un proveedor no comprueba a nombre de quién está la cuenta;
- la billetera, la tarjeta y la cuenta del gerente se guardan sin comprobar que sean suyas;
- un documento o un voucher inventado no se rechaza por alteración ni por no parecer lo que es: se
  revisan el monto y la fecha, y lo demás queda como aviso.

Lo activa y lo apaga solo el gerente (en la app, con un toque escondido en Mi cuenta); todo el
espacio ve una franja mientras está activo, para no olvidar apagarlo.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from app.acceso.aplicacion.autenticar import SesionActiva
from app.acceso.dominio.errores import SinPermiso
from app.acceso.dominio.modelos import Rol
from app.acceso.dominio.puertos import Reloj
from app.categorias.aplicacion.categorias import espacio_de
from app.reglas.dominio.puertos import ModoPrueba


@dataclass(frozen=True)
class EstadoModoPrueba:
    activo: bool
    desde: datetime | None = None


class ConsultarModoPrueba:
    """Lo ven el gerente y sus asistentes: la franja aparece para todo el espacio."""

    def __init__(self, modo: ModoPrueba) -> None:
        self._modo = modo

    def ejecutar(self, sesion: SesionActiva) -> EstadoModoPrueba:
        desde = self._modo.desde(espacio_de(sesion))
        return EstadoModoPrueba(desde is not None, desde)


class CambiarModoPrueba:
    def __init__(self, modo: ModoPrueba, reloj: Reloj) -> None:
        self._modo = modo
        self._reloj = reloj

    def ejecutar(self, sesion: SesionActiva, activo: bool) -> EstadoModoPrueba:
        usuario = sesion.usuario
        if usuario.rol is not Rol.GERENTE:
            raise SinPermiso()
        ahora = self._reloj()
        self._modo.cambiar(usuario.id, activo, usuario.id, ahora)
        desde = self._modo.desde(usuario.id)
        return EstadoModoPrueba(desde is not None, desde)


def en_prueba(modo: ModoPrueba | None) -> Callable[[UUID], bool]:
    """Para los que solo preguntan si el espacio está en modo prueba."""
    if modo is None:
        return lambda _gerente_id: False
    return lambda gerente_id: modo.desde(gerente_id) is not None
