"""Puertos de las notificaciones."""

from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from datetime import date, datetime
from types import TracebackType
from typing import Protocol, Self
from uuid import UUID

from app.notificaciones.dominio.modelos import CuotaPendiente, Notificacion, Suscripcion


class RepositorioNotificaciones(Protocol):
    def agregar(self, notificacion: Notificacion) -> bool:
        """Guarda la notificación. False si ya existía una con la misma clave de evento para ese
        destinatario: el evento ya se notificó."""
        ...

    def de(self, destinatario_id: UUID, limite: int) -> list[Notificacion]:
        """Las más recientes primero."""
        ...

    def contar_no_leidas(self, destinatario_id: UUID) -> int: ...

    def marcar_leida(self, destinatario_id: UUID, notificacion_id: UUID, ahora: datetime) -> bool:
        """Solo una del propio destinatario. False si no existe para él."""
        ...

    def marcar_todas_leidas(self, destinatario_id: UUID, ahora: datetime) -> int: ...


class PublicadorAvisos(Protocol):
    """Avisa en tiempo real a las sesiones abiertas de una cuenta que tiene una notificación
    nueva. Un fallo no pierde nada: la notificación ya está guardada."""

    def avisar(self, notificacion: Notificacion) -> None: ...


class SuscriptorAvisos(Protocol):
    def escuchar(self, destinatario_id: UUID) -> AsyncIterator[str]:
        """Ids de las notificaciones nuevas del destinatario, a medida que llegan. Sin novedades,
        entrega "" cada segundo: así quien escucha puede enviar latidos o dejar de escuchar."""
        ...


class UnidadNotificaciones(Protocol):
    @property
    def notificaciones(self) -> RepositorioNotificaciones: ...

    def __enter__(self) -> Self: ...

    def __exit__(
        self,
        tipo: type[BaseException] | None,
        error: BaseException | None,
        traza: TracebackType | None,
    ) -> None: ...


FabricaUnidadNotificaciones = Callable[[], UnidadNotificaciones]


class RepositorioSuscripciones(Protocol):
    def guardar(self, suscripcion: Suscripcion) -> None:
        """Agrega la suscripción o, si el navegador ya estaba suscrito, la pasa a esta cuenta con
        sus claves nuevas."""
        ...

    def quitar(self, usuario_id: UUID, endpoint: str) -> bool:
        """Solo una de la propia cuenta. False si no existía para ella."""
        ...

    def quitar_endpoint(self, endpoint: str) -> None:
        """La que el servicio de avisos dio por vencida, sea de quien sea."""
        ...

    def de(self, usuario_id: UUID) -> list[Suscripcion]: ...


class RepositorioVencimientos(Protocol):
    def vencen(self, dia: date) -> list[CuotaPendiente]:
        """Las cuotas sin pago vigente de las deudas registradas que vencen ese día, de todos
        los espacios."""
        ...

    def vencidas(self, dia: date) -> list[CuotaPendiente]:
        """Las cuotas sin pago vigente de las deudas registradas que vencieron antes de ese día,
        de todos los espacios."""
        ...

    def destinatarios(self, gerente_id: UUID) -> list[UUID]:
        """El gerente y sus asistentes vigentes: ni eliminadas ni bloqueadas."""
        ...


class UnidadAvisosDispositivo(Protocol):
    @property
    def notificaciones(self) -> RepositorioNotificaciones: ...

    @property
    def suscripciones(self) -> RepositorioSuscripciones: ...

    @property
    def vencimientos(self) -> RepositorioVencimientos: ...

    def __enter__(self) -> Self: ...

    def __exit__(
        self,
        tipo: type[BaseException] | None,
        error: BaseException | None,
        traza: TracebackType | None,
    ) -> None: ...


# El aviso de lo que vence hoy se repite cada 10 minutos: uno que no se entregó en ese plazo ya
# lo reemplaza el siguiente, y el navegador no recibe una fila de avisos viejos al volver a abrirse.
VIGENCIA_AVISO_SEGUNDOS = 10 * 60


@dataclass(frozen=True)
class MensajePush:
    titulo: str
    cuerpo: str
    # A dónde lleva el aviso al tocarlo, dentro de la aplicación.
    url: str
    # Uno nuevo con la misma etiqueta reemplaza al anterior en el dispositivo; con otra, se suma.
    etiqueta: str
    # Cuánto espera el servicio de avisos a un dispositivo apagado o sin conexión.
    vigencia_segundos: int = VIGENCIA_AVISO_SEGUNDOS


class EnviadorPush(Protocol):
    @property
    def clave_publica(self) -> str | None:
        """La clave pública VAPID (base64url) para suscribir navegadores; None si los avisos en el
        dispositivo no están configurados."""
        ...

    def enviar(self, suscripcion: Suscripcion, mensaje: MensajePush) -> bool:
        """Entrega el aviso. False si el servicio dijo que la suscripción ya no existe (el
        navegador la revocó): hay que olvidarla. Un fallo pasajero se registra y devuelve True."""
        ...
