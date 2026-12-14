from datetime import date
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field

from app.core.esquemas import Entrada
from app.reportes.dominio.modelos import (
    CuotaReporte,
    EstadoCuotaReporte,
    ReporteMes,
    ResumenMes,
    SerieMensual,
)


def _mes(dia: date) -> str:
    return f"{dia:%Y-%m}"


def _soles(importe: Decimal) -> str:
    """Siempre con dos decimales: «0.00», no «0»."""
    return f"{importe:.2f}"


class ResumenMesSalida(BaseModel):
    """Importes como texto con dos decimales, como en el resto de la API."""

    mes: str
    total: str
    pagado: str
    por_pagar: str
    vencido: str
    cuotas: int
    cuotas_pagadas: int

    @classmethod
    def desde(cls, r: ResumenMes) -> "ResumenMesSalida":
        return cls(
            mes=_mes(r.mes),
            total=_soles(r.total),
            pagado=_soles(r.pagado),
            por_pagar=_soles(r.por_pagar),
            vencido=_soles(r.vencido),
            cuotas=r.cuotas,
            cuotas_pagadas=r.cuotas_pagadas,
        )


class SerieMensualSalida(BaseModel):
    hoy: date
    meses: list[ResumenMesSalida]

    @classmethod
    def desde(cls, serie: SerieMensual) -> "SerieMensualSalida":
        return cls(hoy=serie.hoy, meses=[ResumenMesSalida.desde(m) for m in serie.meses])


class CuotaReporteSalida(BaseModel):
    deuda_id: UUID
    concepto: str
    categoria: str | None
    cuota: int
    cuotas: int
    importe: str
    vence_el: date
    estado: EstadoCuotaReporte
    pagado_el: date | None
    pagado_por: str | None

    @classmethod
    def desde(cls, c: CuotaReporte, nombres: dict[UUID, str]) -> "CuotaReporteSalida":
        return cls(
            deuda_id=c.deuda_id,
            concepto=c.concepto,
            categoria=c.categoria,
            cuota=c.cuota,
            cuotas=c.cuotas,
            importe=_soles(c.importe),
            vence_el=c.vence_el,
            estado=c.estado,
            pagado_el=c.pagado_el,
            pagado_por=nombres.get(c.pagado_por) if c.pagado_por else None,
        )


class ReporteMesSalida(BaseModel):
    hoy: date
    resumen: ResumenMesSalida
    cuotas: list[CuotaReporteSalida]

    @classmethod
    def desde(cls, reporte: ReporteMes) -> "ReporteMesSalida":
        return cls(
            hoy=reporte.hoy,
            resumen=ResumenMesSalida.desde(reporte.resumen),
            cuotas=[CuotaReporteSalida.desde(c, reporte.nombres) for c in reporte.cuotas],
        )


class EnvioReporteEntrada(Entrada):
    # Vacío: va al correo de la cuenta del gerente.
    para: list[str] = Field(default_factory=list, max_length=10)
    mensaje: str | None = Field(default=None, max_length=500)


class EnvioReporteSalida(BaseModel):
    enviado_a: list[str]
