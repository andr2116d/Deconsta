"""Avisos en el dispositivo (Web Push): suscribir el navegador de una cuenta y avisar, sin que la
aplicación esté abierta, de las cuotas que vencen hoy.

El aviso de una cuota que vence hoy llega al gerente y a sus asistentes vigentes. En sus
notificaciones queda una sola vez, con una clave por cuota y día; en el dispositivo se repite en
cada vuelta de la tarea programada mientras la cuota siga sin un pago registrado.
"""

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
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
    VIGENCIA_AVISO_SEGUNDOS,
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


def _numero(cuota: VenceHoy) -> str:
    return f" (cuota {cuota.cuota} de {cuota.cuotas})" if cuota.cuotas > 1 else ""


def _aviso(destinatario_id: UUID, cuota: VenceHoy, ahora: datetime) -> Notificacion:
    return nueva_notificacion(
        destinatario_id,
        TipoNotificacion.CUOTA_VENCE_HOY,
        f"vence-hoy:{cuota.deuda_id}:{cuota.cuota}:{cuota.vence_el.isoformat()}",
        f"Vence hoy: {cuota.concepto}"[:120],
        f"«{cuota.concepto}»{_numero(cuota)} por {formatear_soles(cuota.importe)} vence hoy y aún "
        "no tiene un pago registrado. Págala o registra su pago antes de que termine el día.",
        ahora,
        deuda_id=cuota.deuda_id,
    )


@dataclass(frozen=True)
class _Envio:
    notificacion: Notificacion
    etiqueta: str
    vigencia_segundos: int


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
        """Avisa en el dispositivo de cada cuota que vence hoy y sigue sin pagarse; en las
        notificaciones, solo la primera vez. Devuelve cuántos avisos se mandaron en esta vuelta."""
        ahora = self._reloj()
        local = ahora.astimezone(self._zona)
        hoy = local.date()
        # Una etiqueta por vuelta: el aviso de cada vuelta se suma a los anteriores en el
        # dispositivo, aunque la persona no haya abierto ni descartado los de antes.
        vuelta = f"{local:%Y%m%d%H%M}"
        envios: list[_Envio] = []
        nuevas: list[Notificacion] = []
        with self._unidad() as uow:
            destinatarios: dict[UUID, list[UUID]] = {}

            def de_su_equipo(cuota: VenceHoy) -> list[UUID]:
                if cuota.gerente_id not in destinatarios:
                    destinatarios[cuota.gerente_id] = list(
                        uow.vencimientos.destinatarios(cuota.gerente_id)
                    )
                return destinatarios[cuota.gerente_id]

            for cuota in uow.vencimientos.vencen(hoy):
                for destinatario_id in de_su_equipo(cuota):
                    notificacion = _aviso(destinatario_id, cuota, ahora)
                    if uow.notificaciones.agregar(notificacion):
                        nuevas.append(notificacion)
                    envios.append(
                        _Envio(
                            notificacion,
                            f"vence-hoy-{cuota.deuda_id}-{cuota.cuota}-{vuelta}",
                            VIGENCIA_AVISO_SEGUNDOS,
                        )
                    )
            suscripciones = {
                e.notificacion.destinatario_id: uow.suscripciones.de(e.notificacion.destinatario_id)
                for e in envios
            }
        # Ya confirmadas: la campana de quien tenga la aplicación abierta se actualiza ahora.
        for notificacion in nuevas:
            try:
                self._publicador.avisar(notificacion)
            except Exception:
                logger.warning("No se pudo avisar en tiempo real el aviso %s", notificacion.id)
        self._enviar_al_dispositivo(envios, suscripciones)
        return len(envios)

    def _enviar_al_dispositivo(
        self, envios: list[_Envio], suscripciones: dict[UUID, list[Suscripcion]]
    ) -> None:
        if self._enviador.clave_publica is None:
            return
        vencidas: set[str] = set()
        for envio in envios:
            notificacion = envio.notificacion
            mensaje = MensajePush(
                notificacion.titulo,
                notificacion.cuerpo,
                RUTA_POR_PAGAR,
                envio.etiqueta,
                envio.vigencia_segundos,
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
