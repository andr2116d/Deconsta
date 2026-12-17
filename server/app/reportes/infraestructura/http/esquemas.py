from datetime import date
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field

from app.core.esquemas import Entrada
from app.reportes.dominio.modelos import (
    CuotaReporte,
    EstadoCuotaReporte,
    ReporteMes,
    ResumenEntidad,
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
    # Lo pagado de mora por pagar tarde, lo que falta de ella y la que corre hoy en lo vencido.
    mora: str = "0.00"
    mora_pendiente: str = "0.00"
    mora_hoy: str = "0.00"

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
            mora=_soles(r.mora),
            mora_pendiente=_soles(r.mora_pendiente),
            mora_hoy=_soles(r.mora_hoy),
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
    # La `clave` de su fila en `entidades`; nula: «Otras».
    entidad: str | None
    # Lo pagado de mora con la cuota y lo que falta de ella.
    mora: str = "0.00"
    mora_pendiente: str = "0.00"
    # La tasa diaria de la deuda; sin pagar, la mora de hoy; los días de atraso, y el total: lo
    # pagado (cuota con su mora) o lo que se debe hoy.
    mora_diaria: str | None = None
    mora_hoy: str = "0.00"
    dias_atraso: int = 0
    total: str = "0.00"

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
            entidad=c.entidad.clave if c.entidad else None,
            mora=_soles(c.mora),
            mora_pendiente=_soles(c.mora_pendiente),
            mora_diaria=_soles(c.mora_diaria) if c.mora_diaria else None,
            mora_hoy=_soles(c.mora_hoy),
            dias_atraso=c.dias_atraso,
            total=_soles(c.total),
        )


class ResumenEntidadSalida(BaseModel):
    """Lo de una entidad en el mes. `clave`, `nombre` y `ruc` nulos: «Otras», las deudas cuyo
    documento no dice quién cobra. `proveedor`: es uno de los proveedores registrados."""

    clave: str | None
    nombre: str | None
    ruc: str | None
    proveedor: bool
    total: str
    pagado: str
    por_pagar: str
    vencido: str
    cuotas: int
    cuotas_pagadas: int
    mora: str = "0.00"
    mora_pendiente: str = "0.00"
    mora_hoy: str = "0.00"

    @classmethod
    def desde(cls, r: ResumenEntidad) -> "ResumenEntidadSalida":
        return cls(
            clave=r.entidad.clave if r.entidad else None,
            nombre=r.entidad.nombre if r.entidad else None,
            ruc=r.entidad.ruc if r.entidad else None,
            proveedor=r.entidad.proveedor if r.entidad else False,
            total=_soles(r.total),
            pagado=_soles(r.pagado),
            por_pagar=_soles(r.por_pagar),
            vencido=_soles(r.vencido),
            cuotas=r.cuotas,
            cuotas_pagadas=r.cuotas_pagadas,
            mora=_soles(r.mora),
            mora_pendiente=_soles(r.mora_pendiente),
            mora_hoy=_soles(r.mora_hoy),
        )


class ReporteMesSalida(BaseModel):
    hoy: date
    resumen: ResumenMesSalida
    cuotas: list[CuotaReporteSalida]
    # De la que suma más a la que suma menos; «Otras» al final.
    entidades: list[ResumenEntidadSalida]

    @classmethod
    def desde(cls, reporte: ReporteMes) -> "ReporteMesSalida":
        return cls(
            hoy=reporte.hoy,
            resumen=ResumenMesSalida.desde(reporte.resumen),
            cuotas=[CuotaReporteSalida.desde(c, reporte.nombres) for c in reporte.cuotas],
            entidades=[ResumenEntidadSalida.desde(e) for e in reporte.entidades],
        )


class EnvioReporteEntrada(Entrada):
    # Vacío: va al correo de la cuenta del gerente.
    para: list[str] = Field(default_factory=list, max_length=10)
    mensaje: str | None = Field(default=None, max_length=500)


class EnvioReporteSalida(BaseModel):
    enviado_a: list[str]
