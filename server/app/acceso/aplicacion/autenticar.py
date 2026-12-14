from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from app.acceso.aplicacion.pasos import pasos_de
from app.acceso.dominio.errores import NoAutenticado, SesionNoEncontrada
from app.acceso.dominio.incorporacion import PasoPendiente
from app.acceso.dominio.modelos import (
    RENOVAR_SESION_CADA,
    Accion,
    DuracionSesion,
    EventoAuditoria,
    Sesion,
    Usuario,
    huella_token,
)
from app.acceso.dominio.puertos import FabricaUnidadDeTrabajo, Reloj


@dataclass(frozen=True)
class SesionActiva:
    sesion_id: UUID
    usuario: Usuario
    # Se recalculan en cada solicitud: si se publica una versión nueva de los documentos, las
    # sesiones abiertas vuelven a pedir la aceptación.
    pasos_pendientes: tuple[PasoPendiente, ...] = ()
    recordar: bool = False
    expira_en: datetime | None = None
    # Esta solicitud extendió el plazo de una sesión recordada: la cookie debe extenderse también.
    renovada: bool = False


class Autenticar:
    def __init__(
        self, unidad: FabricaUnidadDeTrabajo, reloj: Reloj, duracion: DuracionSesion
    ) -> None:
        self._unidad = unidad
        self._reloj = reloj
        self._duracion = duracion

    def ejecutar(self, token: str | None) -> SesionActiva:
        if not token:
            raise NoAutenticado()
        with self._unidad() as uow:
            ahora = self._reloj()
            sesion = uow.sesiones.vigente(huella_token(token), ahora)
            usuario = uow.usuarios.por_id(sesion.usuario_id, bloquear=False) if sesion else None
            if sesion is None or usuario is None or usuario.bloqueada or usuario.eliminada:
                raise NoAutenticado()
            pasos = pasos_de(uow, usuario, ahora)
            expira_en, renovada = sesion.expira_en, False
            usada_en = sesion.usada_en or sesion.creada_en
            if ahora - usada_en >= RENOVAR_SESION_CADA:
                # Cada uso cuenta: una sesión recordada vuelve a tener su plazo completo. Las
                # demás solo anotan el uso; su plazo sigue contando desde el ingreso.
                if sesion.recordar:
                    expira_en, renovada = ahora + self._duracion.recordada, True
                uow.sesiones.renovar(sesion.id, ahora, expira_en)
        return SesionActiva(sesion.id, usuario, pasos, sesion.recordar, expira_en, renovada)


class CerrarSesion:
    def __init__(self, unidad: FabricaUnidadDeTrabajo, reloj: Reloj) -> None:
        self._unidad = unidad
        self._reloj = reloj

    def ejecutar(self, token: str | None) -> None:
        """Revoca la sesión si sigue vigente. Cerrar una sesión ya cerrada no es un error."""
        if not token:
            return
        with self._unidad() as uow:
            ahora = self._reloj()
            sesion = uow.sesiones.vigente(huella_token(token), ahora)
            if sesion is None:
                return
            uow.sesiones.revocar(sesion.id, ahora, "cierre_sesion")
            uow.auditoria.registrar(
                EventoAuditoria(
                    Accion.CIERRE_SESION, actor_id=sesion.usuario_id, cuenta_id=sesion.usuario_id
                )
            )


@dataclass(frozen=True)
class SesionAbierta:
    sesion: Sesion
    actual: bool


class ConsultarSesiones:
    """Dónde tiene la cuenta su sesión abierta, para cerrar la de un dispositivo que ya no usa."""

    def __init__(self, unidad: FabricaUnidadDeTrabajo, reloj: Reloj) -> None:
        self._unidad = unidad
        self._reloj = reloj

    def ejecutar(self, activa: SesionActiva) -> list[SesionAbierta]:
        with self._unidad() as uow:
            sesiones = uow.sesiones.vigentes_de(activa.usuario.id, self._reloj())
        # La de este dispositivo va primero.
        return sorted(
            (SesionAbierta(s, s.id == activa.sesion_id) for s in sesiones),
            key=lambda abierta: not abierta.actual,
        )


class CerrarSesiones:
    """Cierra la sesión de otro dispositivo de la cuenta, o todas menos la de este."""

    def __init__(self, unidad: FabricaUnidadDeTrabajo, reloj: Reloj) -> None:
        self._unidad = unidad
        self._reloj = reloj

    def una(self, activa: SesionActiva, sesion_id: UUID) -> None:
        with self._unidad() as uow:
            ahora = self._reloj()
            abiertas = {s.id for s in uow.sesiones.vigentes_de(activa.usuario.id, ahora)}
            # La de otra cuenta responde igual que una inexistente.
            if sesion_id not in abiertas:
                raise SesionNoEncontrada()
            uow.sesiones.revocar(sesion_id, ahora, "cierre_remoto")
            uow.auditoria.registrar(
                EventoAuditoria(
                    Accion.CIERRE_SESION,
                    actor_id=activa.usuario.id,
                    cuenta_id=activa.usuario.id,
                    detalle={"sesion_id": str(sesion_id), "desde_otro_dispositivo": True},
                )
            )

    def las_demas(self, activa: SesionActiva) -> int:
        with self._unidad() as uow:
            ahora = self._reloj()
            cerradas = uow.sesiones.revocar_de_usuario(
                activa.usuario.id, ahora, "cierre_remoto", excepto=activa.sesion_id
            )
            if cerradas:
                uow.auditoria.registrar(
                    EventoAuditoria(
                        Accion.CIERRE_SESION,
                        actor_id=activa.usuario.id,
                        cuenta_id=activa.usuario.id,
                        detalle={"cerradas": cerradas, "desde_otro_dispositivo": True},
                    )
                )
        return cerradas
