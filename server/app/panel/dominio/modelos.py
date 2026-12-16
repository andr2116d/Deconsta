"""El panel de inicio de cada rol, calculado en el backend.

Gerente («Resumen»): las cifras del mes en curso (lo pagado, lo que espera verificación, lo que
falta y lo vencido) y lo atrasado de meses anteriores; la bandeja de lo que espera su decisión
(deudas por autorizar o por revisar, pagos por verificar y moras por aprobar), de la más próxima a
vencer a la más lejana; y cada cuota que falta pagar, para pedir que la paguen.

Asistente («Mi jornada»): cada cuota que falta pagar, con el pedido del gerente o el motivo con que
devolvió su último pago; cuántos le devolvieron y lo suyo que espera al gerente.

Las cuotas que faltan pagar son, como en «Por pagar», las del mes en curso y las atrasadas.
"""

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from app.deudas.dominio.modelos import LugarPago


class TipoPendiente(StrEnum):
    AUTORIZAR_DEUDA = "autorizar_deuda"
    REVISAR_DEUDA = "revisar_deuda"
    VERIFICAR_PAGO = "verificar_pago"
    APROBAR_MORA = "aprobar_mora"


@dataclass(frozen=True)
class Pendiente:
    tipo: TipoPendiente
    # El id de la deuda, del pago o de la mora, según el tipo.
    id: UUID
    deuda_id: UUID
    concepto: str
    importe: Decimal
    vence_el: date
    # Quién lo dejó para el gerente.
    por: UUID
    desde: datetime


@dataclass(frozen=True)
class CuotaProxima:
    deuda_id: UUID
    concepto: str
    categoria_id: UUID | None
    cuota: int
    cuotas: int
    importe: Decimal
    vence_el: date
    lugares_pago: tuple[LugarPago, ...]
    # El pedido pendiente del gerente para pagarla, si lo hay.
    pedido_id: UUID | None = None
    pedido_a: UUID | None = None
    nota: str | None = None
    # El gerente devolvió su último pago con este motivo: hay que volver a pagarla.
    devuelta: str | None = None
    # Cuándo se registró la deuda y quién la cobra (nulo: el documento no lo dice).
    registrada_en: datetime | None = None
    entidad: str | None = None
    # La mora diaria pactada (porcentaje) y la de hoy, con los días de atraso que cuenta.
    mora_diaria: Decimal | None = None
    mora: Decimal = Decimal("0")
    mora_dias: int = 0
    # La cobra un proveedor registrado: la asistente la paga con un botón, sin subir voucher.
    de_proveedor: bool = False

    @property
    def total(self) -> Decimal:
        return self.importe + self.mora


@dataclass(frozen=True)
class MoraPendiente:
    """Una cuota pagada a la que le faltó mora diaria: se completa con otro voucher."""

    pago_id: UUID
    deuda_id: UUID
    concepto: str
    categoria_id: UUID | None
    cuota: int
    cuotas: int
    pendiente: Decimal
    pagado_el: date


@dataclass(frozen=True)
class CifrasMes:
    """Las cuotas que vencen en el mes en curso: `total` = `pagado` + `por_verificar` +
    `por_pagar`; `vencido` es parte de `por_pagar`. `atrasado` son las de meses anteriores que
    siguen sin pagarse, aparte del total del mes."""

    total: Decimal
    pagado: Decimal
    por_verificar: Decimal
    por_pagar: Decimal
    vencido: Decimal
    atrasado: Decimal
    cuotas_atrasadas: int


@dataclass(frozen=True)
class PanelGerente:
    por_pagar: Decimal
    cuotas_por_pagar: int
    vencidas: int
    pagado_mes: Decimal
    pagos_mes: int
    pendientes: list[Pendiente]
    # Lo que falta pagar, de la que vence antes a la que vence después.
    cuotas: list[CuotaProxima]
    mes: CifrasMes
    moras_pendientes: list[MoraPendiente] = field(default_factory=list)


@dataclass(frozen=True)
class PanelAsistente:
    por_completar: int
    # Cuotas por pagar cuyo último pago lo devolvió el gerente.
    devueltas: int
    # Lo que la asistente dejó y espera al gerente.
    en_manos_del_gerente: int
    # Lo que falta pagar, de la que vence antes a la que vence después.
    cuotas: list[CuotaProxima]
    # Sobre este importe, lo que registre espera la autorización; None: sin límite.
    limite: Decimal | None
    moras_pendientes: list[MoraPendiente] = field(default_factory=list)
