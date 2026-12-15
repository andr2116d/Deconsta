"""La tarjeta con la que el gerente pagará a sus proveedores.

Solo el gerente la registra, la ve y la quita. Se muestra la marca, los últimos cuatro dígitos,
el titular y el vencimiento; el número completo, solo tras volver a pedir la contraseña, y el
código de seguridad nunca: se guarda aparte y solo se usará dentro del servidor al pagar.

Es para pruebas: no se lanza con tarjetas reales (PCI DSS no permite guardar el código de
seguridad).
"""

from collections.abc import Callable

from app.acceso.aplicacion.autenticar import SesionActiva
from app.acceso.aplicacion.limites import exigir_cupo
from app.acceso.dominio.errores import SinPermiso
from app.acceso.dominio.modelos import Accion, EventoAuditoria, Rol
from app.acceso.dominio.puertos import LimitadorSolicitudes, Limite, ProtectorContrasenas, Reloj
from app.proveedores.dominio.errores import (
    ContrasenaIncorrecta,
    CuentaPagoNoRegistrada,
    DatosCuentaInvalidos,
    TarjetaNoRegistrada,
)
from app.proveedores.dominio.modelos import (
    CuentaGuardada,
    DatosTarjeta,
    TarjetaGuardada,
    clave_internet_valida,
    es_bcp,
    validar_cuenta,
)
from app.proveedores.dominio.puertos import UnidadProveedores


class _OperacionTarjeta:
    def __init__(
        self,
        unidad: Callable[[], UnidadProveedores],
        limitador: LimitadorSolicitudes,
        limite: Limite,
        reloj: Reloj,
    ) -> None:
        self._unidad = unidad
        self._limitador = limitador
        self._limite = limite
        self._reloj = reloj

    def _gerente(self, sesion: SesionActiva, *, consumir: bool = False) -> None:
        if sesion.usuario.rol is not Rol.GERENTE:
            raise SinPermiso()
        if consumir:
            exigir_cupo(self._limitador, (self._limite, str(sesion.usuario.id)))

    @staticmethod
    def _auditar(uow: UnidadProveedores, accion: Accion, sesion: SesionActiva) -> None:
        uow.auditoria.registrar(
            EventoAuditoria(accion, actor_id=sesion.usuario.id, cuenta_id=sesion.usuario.id)
        )


class ConsultarTarjeta(_OperacionTarjeta):
    def ejecutar(self, sesion: SesionActiva) -> TarjetaGuardada | None:
        self._gerente(sesion)
        with self._unidad() as uow:
            return uow.tarjetas.de(sesion.usuario.id)


class RegistrarTarjeta(_OperacionTarjeta):
    def ejecutar(self, sesion: SesionActiva, datos: dict[str, object]) -> TarjetaGuardada:
        self._gerente(sesion, consumir=True)
        ahora = self._reloj()
        tarjeta = DatosTarjeta.validar(datos, ahora.date())
        with self._unidad() as uow:
            uow.tarjetas.guardar(sesion.usuario.id, tarjeta, ahora)
            self._auditar(uow, Accion.TARJETA_REGISTRADA, sesion)
            guardada = uow.tarjetas.de(sesion.usuario.id)
        assert guardada is not None
        return guardada


class RevelarTarjeta(_OperacionTarjeta):
    """El número completo, tras volver a pedir la contraseña. El intento cuenta en el límite."""

    def __init__(
        self,
        unidad: Callable[[], UnidadProveedores],
        limitador: LimitadorSolicitudes,
        limite: Limite,
        reloj: Reloj,
        contrasenas: ProtectorContrasenas,
    ) -> None:
        super().__init__(unidad, limitador, limite, reloj)
        self._contrasenas = contrasenas

    def ejecutar(self, sesion: SesionActiva, contrasena: str) -> str:
        self._gerente(sesion, consumir=True)
        if not self._contrasenas.verificar(sesion.usuario.contrasena_hash, contrasena):
            raise ContrasenaIncorrecta(campos={"contrasena": "La contraseña no es correcta."})
        with self._unidad() as uow:
            numero = uow.tarjetas.numero(sesion.usuario.id)
            if numero is None:
                raise TarjetaNoRegistrada()
            self._auditar(uow, Accion.TARJETA_REVELADA, sesion)
        return numero


class EliminarTarjeta(_OperacionTarjeta):
    def ejecutar(self, sesion: SesionActiva) -> None:
        self._gerente(sesion, consumir=True)
        with self._unidad() as uow:
            if not uow.tarjetas.eliminar(sesion.usuario.id):
                raise TarjetaNoRegistrada()
            self._auditar(uow, Accion.TARJETA_ELIMINADA, sesion)


class ConsultarCuentaPago(_OperacionTarjeta):
    """La cuenta bancaria del gerente, junto a su tarjeta y sus billeteras."""

    def ejecutar(self, sesion: SesionActiva) -> CuentaGuardada | None:
        self._gerente(sesion)
        with self._unidad() as uow:
            return uow.cuentas_pago.de(sesion.usuario.id)


class RegistrarCuentaPago(_OperacionTarjeta):
    """Registrar otra vez la cuenta la reemplaza. Una cuenta del BCP lleva la clave de internet,
    con la que las asistentes pagan por transferencia desde el celular: la primera vez es
    obligatoria; después, sin clave, se conserva la guardada."""

    def ejecutar(self, sesion: SesionActiva, datos: dict[str, object]) -> CuentaGuardada:
        self._gerente(sesion, consumir=True)
        errores: dict[str, str] = {}
        cuenta = validar_cuenta(datos, errores)
        clave = str(datos.get("clave") or "").strip() or None
        if cuenta is not None and es_bcp(cuenta.banco):
            if clave is not None and not clave_internet_valida(clave):
                errores["clave"] = "La clave de internet del BCP son 6 dígitos."
            elif clave is None:
                with self._unidad() as uow:
                    anterior = uow.cuentas_pago.de(sesion.usuario.id)
                if anterior is None or not anterior.con_clave or not es_bcp(anterior.cuenta.banco):
                    errores["clave"] = "Escribe la clave de internet con la que entras al BCP."
        if cuenta is None or errores:
            raise DatosCuentaInvalidos(campos=errores)
        with self._unidad() as uow:
            uow.cuentas_pago.guardar(sesion.usuario.id, cuenta, clave, self._reloj())
            self._auditar(uow, Accion.CUENTA_PAGO_REGISTRADA, sesion)
            guardada = uow.cuentas_pago.de(sesion.usuario.id)
        assert guardada is not None
        return guardada


class EliminarCuentaPago(_OperacionTarjeta):
    def ejecutar(self, sesion: SesionActiva) -> None:
        self._gerente(sesion, consumir=True)
        with self._unidad() as uow:
            if not uow.cuentas_pago.eliminar(sesion.usuario.id):
                raise CuentaPagoNoRegistrada()
            self._auditar(uow, Accion.CUENTA_PAGO_ELIMINADA, sesion)
