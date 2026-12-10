"""Avisos en el dispositivo (Web Push): suscribir el navegador de una cuenta y avisar, sin que la
aplicación esté abierta, de las cuotas que vencen hoy.

El aviso de una cuota que vence hoy llega al gerente y a sus asistentes vigentes. Queda además en
sus notificaciones, con una clave por cuota y día: la tarea programada puede correr varias veces
al día (y recoger las deudas registradas después de la primera vuelta) sin repetir ningún aviso.
"""

import logging
import re
from collections.abc import Callable
from datetime import datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from app.acceso.aplicacion.autenticar import SesionActiva
from app.acceso.dominio.puertos import Reloj
from app.notificaciones.dominio.errores import SuscripcionInvalida
from app.notificaciones.dominio.modelos import (
    Notificacion,
    Suscripcion,
    TipoNotificacion,
    VenceHoy,
    nueva_notificacion,
)
from app.notificaciones.dominio.puertos import (
    EnviadorPush,
    MensajePush,
    PublicadorAvisos,
    UnidadAvisosDispositivo,
)
from app.reglas.dominio.importes import formatear_soles

logger = logging.getLogger(__name__)

# Lo que se abre al tocar el aviso: donde se registra el pago de la cuota.
RUTA_POR_PAGAR = "/pagos-por-completar"
BASE64URL = re.compile(r"[A-Za-z0-9_-]+={0,2}")


def suscripcion_de(usuario_id: UUID, endpoint: str, p256dh: str, auth: str) -> Suscripcion:
    """La suscripción que entregó el navegador (PushSubscription.toJSON), validada."""
    if (
        not endpoint.startswith("https://")
        or len(endpoint) > 1000
        or not (40 <= len(p256dh) <= 200 and BASE64URL.fullmatch(p256dh))
        or not (10 <= len(auth) <= 100 and BASE64URL.fullmatch(auth))
    ):
        raise SuscripcionInvalida()
    return Suscripcion(usuario_id, endpoint, p256dh, auth)


class _OperacionDispositivo:
    def __init__(
        self, unidad: Callable[[], UnidadAvisosDispositivo], enviador: EnviadorPush
    ) -> None:
        self._unidad = unidad
        self._enviador = enviador


class ConsultarClavePush(_OperacionDispositivo):
    def ejecutar(self) -> str | None:
        return self._enviador.clave_publica


class SuscribirDispositivo(_OperacionDispositivo):
    def ejecutar(self, sesion: SesionActiva, endpoint: str, p256dh: str, auth: str) -> None:
        suscripcion = suscripcion_de(sesion.usuario.id, endpoint, p256dh, auth)
        with self._unidad() as uow:
            uow.suscripciones.guardar(suscripcion)


class QuitarDispositivo(_OperacionDispositivo):
    def ejecutar(self, sesion: SesionActiva, endpoint: str) -> None:
        """Deja de avisar a ese navegador. Si ya no estaba suscrito, no hay nada que hacer."""
        with self._unidad() as uow:
            uow.suscripciones.quitar(sesion.usuario.id, endpoint)


def _aviso(destinatario_id: UUID, cuota: VenceHoy, ahora: datetime) -> Notificacion:
    numero = f" (cuota {cuota.cuota} de {cuota.cuotas})" if cuota.cuotas > 1 else ""
    return nueva_notificacion(
        destinatario_id,
        TipoNotificacion.CUOTA_VENCE_HOY,
        f"vence-hoy:{cuota.deuda_id}:{cuota.cuota}:{cuota.vence_el.isoformat()}",
        f"Vence hoy: {cuota.concepto}"[:120],
        f"«{cuota.concepto}»{numero} por {formatear_soles(cuota.importe)} vence hoy y aún no "
        "tiene un pago registrado. Págala o registra su pago antes de que termine el día.",
        ahora,
        deuda_id=cuota.deuda_id,
    )


class AvisarVencimientosDeHoy:
    def __init__(
        self,
        unidad: Callable[[], UnidadAvisosDispositivo],
        publicador: PublicadorAvisos,
        enviador: EnviadorPush,
        reloj: Reloj,
        zona: ZoneInfo,
    ) -> None:
        self._unidad = unidad
        self._publicador = publicador
        self._enviador = enviador
        self._reloj = reloj
        self._zona = zona

    def ejecutar(self) -> int:
        """Avisa de cada cuota que vence hoy a quien aún no se le avisó. Devuelve cuántos avisos
        nuevos se crearon."""
        ahora = self._reloj()
        hoy = ahora.astimezone(self._zona).date()
        nuevas: list[tuple[Notificacion, VenceHoy]] = []
        with self._unidad() as uow:
            destinatarios: dict[UUID, list[UUID]] = {}
            for cuota in uow.vencimientos.vencen(hoy):
                if cuota.gerente_id not in destinatarios:
                    destinatarios[cuota.gerente_id] = list(
                        uow.vencimientos.destinatarios(cuota.gerente_id)
                    )
                for destinatario_id in destinatarios[cuota.gerente_id]:
                    notificacion = _aviso(destinatario_id, cuota, ahora)
                    if uow.notificaciones.agregar(notificacion):
                        nuevas.append((notificacion, cuota))
            suscripciones = {
                n.destinatario_id: uow.suscripciones.de(n.destinatario_id) for n, _ in nuevas
            }
        # Ya confirmadas: la campana de quien tenga la aplicación abierta se actualiza ahora.
        for notificacion, _ in nuevas:
            try:
                self._publicador.avisar(notificacion)
            except Exception:
                logger.warning("No se pudo avisar en tiempo real el aviso %s", notificacion.id)
        self._enviar_al_dispositivo(nuevas, suscripciones)
        return len(nuevas)

    def _enviar_al_dispositivo(
        self,
        nuevas: list[tuple[Notificacion, VenceHoy]],
        suscripciones: dict[UUID, list[Suscripcion]],
    ) -> None:
        if self._enviador.clave_publica is None:
            return
        vencidas: set[str] = set()
        for notificacion, cuota in nuevas:
            mensaje = MensajePush(
                notificacion.titulo,
                notificacion.cuerpo,
                RUTA_POR_PAGAR,
                f"vence-hoy-{cuota.deuda_id}-{cuota.cuota}",
            )
            for suscripcion in suscripciones.get(notificacion.destinatario_id, []):
                if suscripcion.endpoint in vencidas:
                    continue
                if not self._enviador.enviar(suscripcion, mensaje):
                    vencidas.add(suscripcion.endpoint)
        if vencidas:
            with self._unidad() as uow:
                for endpoint in vencidas:
                    uow.suscripciones.quitar_endpoint(endpoint)
