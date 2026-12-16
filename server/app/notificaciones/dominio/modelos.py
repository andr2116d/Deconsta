"""Notificaciones de cada cuenta.

Cada una corresponde a un evento real (una deuda registrada, una decisión del gerente, un bloqueo)
y se guarda en la misma transacción que ese evento: si el evento no ocurre, no hay notificación, y
la clave del evento impide repetirla. El aviso en tiempo real solo anuncia que hay una nueva.
"""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID, uuid4


class TipoNotificacion(StrEnum):
    # Para el gerente.
    DEUDA_POR_AUTORIZAR = "DEUDA_POR_AUTORIZAR"
    DEUDA_REGISTRADA = "DEUDA_REGISTRADA"
    REGISTRO_BLOQUEADO = "REGISTRO_BLOQUEADO"
    PAGO_POR_VERIFICAR = "PAGO_POR_VERIFICAR"
    REGISTRO_PAGOS_BLOQUEADO = "REGISTRO_PAGOS_BLOQUEADO"
    MORA_POR_APROBAR = "MORA_POR_APROBAR"
    MORA_COMPLETADA = "MORA_COMPLETADA"
    # Para el gerente y sus asistentes.
    CUOTA_VENCE_HOY = "CUOTA_VENCE_HOY"
    CUOTA_VENCIDA = "CUOTA_VENCIDA"
    # Para la asistente.
    DEUDA_AUTORIZADA = "DEUDA_AUTORIZADA"
    DEUDA_RECHAZADA = "DEUDA_RECHAZADA"
    DEUDA_ANULADA = "DEUDA_ANULADA"
    REGISTRO_DESBLOQUEADO = "REGISTRO_DESBLOQUEADO"
    REGISTRO_PAGOS_DESBLOQUEADO = "REGISTRO_PAGOS_DESBLOQUEADO"
    PAGO_CONFIRMADO = "PAGO_CONFIRMADO"
    PAGO_DEVUELTO = "PAGO_DEVUELTO"
    MORA_APROBADA = "MORA_APROBADA"
    MORA_RECHAZADA = "MORA_RECHAZADA"
    PAGO_PEDIDO = "PAGO_PEDIDO"
    PEDIDO_RETIRADO = "PEDIDO_RETIRADO"


@dataclass(frozen=True)
class Notificacion:
    id: UUID
    destinatario_id: UUID
    tipo: TipoNotificacion
    clave_evento: str
    titulo: str
    cuerpo: str
    creada_en: datetime
    deuda_id: UUID | None = None
    cuenta_id: UUID | None = None
    leida_en: datetime | None = None

    @property
    def leida(self) -> bool:
        return self.leida_en is not None


def nueva_notificacion(
    destinatario_id: UUID,
    tipo: TipoNotificacion,
    clave_evento: str,
    titulo: str,
    cuerpo: str,
    ahora: datetime,
    *,
    deuda_id: UUID | None = None,
    cuenta_id: UUID | None = None,
) -> Notificacion:
    return Notificacion(
        uuid4(), destinatario_id, tipo, clave_evento, titulo, cuerpo, ahora, deuda_id, cuenta_id
    )


@dataclass(frozen=True)
class Suscripcion:
    """Un navegador que la cuenta autorizó para recibir avisos en el dispositivo (Web Push)."""

    usuario_id: UUID
    endpoint: str
    p256dh: str
    auth: str
    # La sesión que la registró: al cerrarse o vencer, el dispositivo deja de recibir avisos.
    sesion_id: UUID | None = None


@dataclass(frozen=True)
class CuotaPendiente:
    """Una cuota de una deuda registrada, que vence hoy o ya venció, sin un pago vigente."""

    gerente_id: UUID
    deuda_id: UUID
    concepto: str
    cuota: int
    cuotas: int
    importe: Decimal
    vence_el: date
