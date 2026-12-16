from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel

from app.acceso.dominio.modelos import Rol
from app.deudas.dominio.modelos import LugarPago
from app.panel.aplicacion.panel import Panel
from app.panel.dominio.modelos import (
    CifrasMes,
    CuotaProxima,
    MoraPendiente,
    Pendiente,
    TipoPendiente,
)


class PendienteSalida(BaseModel):
    tipo: TipoPendiente
    # El id de la deuda, del pago o de la mora, según el tipo.
    id: UUID
    deuda_id: UUID
    concepto: str
    importe: str
    vence_el: date
    por: str
    desde: datetime

    @classmethod
    def desde_pendiente(cls, p: Pendiente, nombres: dict[UUID, str]) -> "PendienteSalida":
        return cls(
            tipo=p.tipo,
            id=p.id,
            deuda_id=p.deuda_id,
            concepto=p.concepto,
            importe=str(p.importe),
            vence_el=p.vence_el,
            por=nombres.get(p.por, ""),
            desde=p.desde,
        )


class PedidoPanelSalida(BaseModel):
    id: UUID
    asistente_id: UUID
    asistente: str
    nota: str | None


class CuotaPanelSalida(BaseModel):
    deuda_id: UUID
    concepto: str
    categoria_id: UUID | None
    cuota: int
    cuotas: int
    importe: str
    vence_el: date
    lugares_pago: list[LugarPago]
    pedido: PedidoPanelSalida | None
    # El motivo con que el gerente devolvió su último pago; nulo si no se devolvió.
    devuelta: str | None
    # Cuándo se registró la deuda.
    registrada_en: datetime | None
    # Quién la cobra: el proveedor registrado o el emisor del documento; nulo si no se sabe.
    entidad: str | None
    # Porcentaje diario de mora; nulo si no cobra.
    mora_diaria: str | None = None
    # La mora de hoy y los días de atraso que cuenta; `total` = `importe` + `mora`.
    mora: str = "0"
    mora_dias: int = 0
    total: str = "0"
    # La cobra un proveedor registrado: la asistente la paga con un botón.
    de_proveedor: bool = False

    @classmethod
    def desde(cls, c: CuotaProxima, nombres: dict[UUID, str]) -> "CuotaPanelSalida":
        return cls(
            deuda_id=c.deuda_id,
            concepto=c.concepto,
            categoria_id=c.categoria_id,
            cuota=c.cuota,
            cuotas=c.cuotas,
            importe=str(c.importe),
            vence_el=c.vence_el,
            lugares_pago=list(c.lugares_pago),
            pedido=PedidoPanelSalida(
                id=c.pedido_id,
                asistente_id=c.pedido_a,
                asistente=nombres.get(c.pedido_a, ""),
                nota=c.nota,
            )
            if c.pedido_id and c.pedido_a
            else None,
            devuelta=c.devuelta,
            registrada_en=c.registrada_en,
            entidad=c.entidad,
            mora_diaria=str(c.mora_diaria) if c.mora_diaria else None,
            mora=str(c.mora),
            mora_dias=c.mora_dias,
            total=str(c.total),
            de_proveedor=c.de_proveedor,
        )


class MoraPendienteSalida(BaseModel):
    pago_id: UUID
    deuda_id: UUID
    concepto: str
    categoria_id: UUID | None
    cuota: int
    cuotas: int
    pendiente: str
    pagado_el: date

    @classmethod
    def desde(cls, m: MoraPendiente) -> "MoraPendienteSalida":
        return cls(
            pago_id=m.pago_id,
            deuda_id=m.deuda_id,
            concepto=m.concepto,
            categoria_id=m.categoria_id,
            cuota=m.cuota,
            cuotas=m.cuotas,
            pendiente=str(m.pendiente),
            pagado_el=m.pagado_el,
        )


class CifrasMesSalida(BaseModel):
    total: str
    pagado: str
    por_verificar: str
    por_pagar: str
    vencido: str
    atrasado: str
    cuotas_atrasadas: int

    @classmethod
    def desde(cls, m: CifrasMes) -> "CifrasMesSalida":
        return cls(
            total=str(m.total),
            pagado=str(m.pagado),
            por_verificar=str(m.por_verificar),
            por_pagar=str(m.por_pagar),
            vencido=str(m.vencido),
            atrasado=str(m.atrasado),
            cuotas_atrasadas=m.cuotas_atrasadas,
        )


class ResumenSalida(BaseModel):
    por_pagar: str
    cuotas_por_pagar: int
    vencidas: int
    pagado_mes: str
    pagos_mes: int
    pendientes: list[PendienteSalida]
    # Lo que falta pagar del mes en curso y lo atrasado, de la que vence antes a la que después.
    cuotas: list[CuotaPanelSalida]
    mes: CifrasMesSalida
    # Cuotas pagadas a las que les falta mora diaria.
    moras_pendientes: list[MoraPendienteSalida] = []


class JornadaSalida(BaseModel):
    por_completar: int
    devueltas: int
    en_manos_del_gerente: int
    gerente: str
    # Lo que falta pagar del mes en curso y lo atrasado, de la que vence antes a la que después.
    cuotas: list[CuotaPanelSalida]
    # Sobre este importe, lo que registre espera la autorización; nulo: sin límite.
    limite: str | None
    moras_pendientes: list[MoraPendienteSalida] = []


class PanelSalida(BaseModel):
    hoy: date
    rol: Rol
    resumen: ResumenSalida | None
    jornada: JornadaSalida | None

    @classmethod
    def desde(cls, panel: Panel, rol: Rol, gerente_id: UUID) -> "PanelSalida":
        g, a, nombres = panel.gerente, panel.asistente, panel.nombres
        return cls(
            hoy=panel.hoy,
            rol=rol,
            resumen=ResumenSalida(
                por_pagar=str(g.por_pagar),
                cuotas_por_pagar=g.cuotas_por_pagar,
                vencidas=g.vencidas,
                pagado_mes=str(g.pagado_mes),
                pagos_mes=g.pagos_mes,
                pendientes=[PendienteSalida.desde_pendiente(p, nombres) for p in g.pendientes],
                cuotas=[CuotaPanelSalida.desde(c, nombres) for c in g.cuotas],
                mes=CifrasMesSalida.desde(g.mes),
                moras_pendientes=[MoraPendienteSalida.desde(m) for m in g.moras_pendientes],
            )
            if g
            else None,
            jornada=JornadaSalida(
                por_completar=a.por_completar,
                devueltas=a.devueltas,
                en_manos_del_gerente=a.en_manos_del_gerente,
                gerente=nombres.get(gerente_id, ""),
                cuotas=[CuotaPanelSalida.desde(c, nombres) for c in a.cuotas],
                limite=str(a.limite) if a.limite is not None else None,
                moras_pendientes=[MoraPendienteSalida.desde(m) for m in a.moras_pendientes],
            )
            if a
            else None,
        )
