"""Reporte mensual del gerente: cuánto venció cada mes y qué pasó con cada cuota.

Una cuota cuenta en el mes en que vence. Es «pagada» si tiene un pago confirmado, «por verificar»
si su pago espera la verificación del gerente, «vencida» si falta pagarla y su fecha ya pasó, y
«pendiente» si falta pagarla y aún no vence. Solo cuentan las deudas registradas: las que esperan
la autorización, las rechazadas y las anuladas no se pagan.

Es el único lugar donde se ven las cuotas ya pagadas: «Por pagar», el calendario y el historial
muestran solo lo que falta pagar.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

# Meses de la serie del gráfico: el año que termina en el mes en curso.
MESES_SERIE = 12


class EstadoCuotaReporte(StrEnum):
    PAGADA = "pagada"
    POR_VERIFICAR = "por_verificar"
    PENDIENTE = "pendiente"
    VENCIDA = "vencida"

    @property
    def pagada(self) -> bool:
        """Tiene un pago vigente: confirmado o a la espera de verificación."""
        return self in (EstadoCuotaReporte.PAGADA, EstadoCuotaReporte.POR_VERIFICAR)


@dataclass(frozen=True)
class CuotaReporte:
    deuda_id: UUID
    concepto: str
    categoria: str | None
    cuota: int
    cuotas: int
    importe: Decimal
    vence_el: date
    estado: EstadoCuotaReporte
    pagado_el: date | None = None
    pagado_por: UUID | None = None


@dataclass(frozen=True)
class ResumenMes:
    """Las cifras de un mes. `total` = `pagado` + `por_pagar`; `vencido` es parte de
    `por_pagar`, no se suma aparte."""

    mes: date
    total: Decimal = Decimal("0")
    pagado: Decimal = Decimal("0")
    por_pagar: Decimal = Decimal("0")
    vencido: Decimal = Decimal("0")
    cuotas: int = 0
    cuotas_pagadas: int = 0

    @classmethod
    def de(cls, mes: date, cuotas: list[CuotaReporte]) -> "ResumenMes":
        pagadas = [c for c in cuotas if c.estado.pagada]
        sin_pagar = [c for c in cuotas if not c.estado.pagada]
        cero = Decimal("0")
        return cls(
            mes=mes,
            total=sum((c.importe for c in cuotas), cero),
            pagado=sum((c.importe for c in pagadas), cero),
            por_pagar=sum((c.importe for c in sin_pagar), cero),
            vencido=sum(
                (c.importe for c in sin_pagar if c.estado is EstadoCuotaReporte.VENCIDA), cero
            ),
            cuotas=len(cuotas),
            cuotas_pagadas=len(pagadas),
        )


@dataclass(frozen=True)
class SerieMensual:
    hoy: date
    meses: list[ResumenMes]


@dataclass(frozen=True)
class ReporteMes:
    hoy: date
    resumen: ResumenMes
    cuotas: list[CuotaReporte]
    # El nombre de cada cuenta que pagó alguna cuota, y el del gerente dueño del espacio.
    nombres: dict[UUID, str] = field(default_factory=dict)
    gerente: str = ""
    # Lo de meses anteriores que a la fecha sigue sin pagarse.
    atrasadas: list[CuotaReporte] = field(default_factory=list)
    # Las cifras del mes anterior, para comparar.
    anterior: ResumenMes | None = None
