"""Consultas de Postgres para los reportes. Solo lee y no toca columnas cifradas: el titular y el
código de pago no forman parte del reporte."""

from datetime import date
from types import TracebackType
from typing import Self
from uuid import UUID

from sqlalchemy import Connection, Engine, text

from app.acceso.infraestructura.cifrado import CifradorDatos
from app.deudas.infraestructura.persistencia import PAGO_VIGENTE
from app.documentos.infraestructura.persistencia import RepositorioCuentasSql
from app.reportes.dominio.modelos import CuotaReporte, EstadoCuotaReporte


def _estado(pago: str | None, vence_el: date, hoy: date) -> EstadoCuotaReporte:
    if pago == "confirmado":
        return EstadoCuotaReporte.PAGADA
    if pago == "por_verificar":
        return EstadoCuotaReporte.POR_VERIFICAR
    return EstadoCuotaReporte.VENCIDA if vence_el < hoy else EstadoCuotaReporte.PENDIENTE


class RepositorioReportesSql:
    def __init__(self, conexion: Connection) -> None:
        self._conexion = conexion

    def cuotas_entre(
        self, gerente_id: UUID, desde: date, hasta: date, hoy: date
    ) -> list[CuotaReporte]:
        return self._cuotas(
            "c.vence_el BETWEEN :desde AND :hasta",
            {"gerente_id": gerente_id, "desde": desde, "hasta": hasta},
            hoy,
        )

    def sin_pagar_antes(self, gerente_id: UUID, antes_de: date, hoy: date) -> list[CuotaReporte]:
        return self._cuotas(
            "c.vence_el < :antes_de AND p.estado IS NULL",
            {"gerente_id": gerente_id, "antes_de": antes_de},
            hoy,
        )

    def _cuotas(
        self, condicion: str, parametros: dict[str, object], hoy: date
    ) -> list[CuotaReporte]:
        filas = self._conexion.execute(
            text(
                "SELECT c.deuda_id, d.concepto, cat.nombre AS categoria, c.numero AS cuota,"
                " (SELECT count(*) FROM cuota_deuda t WHERE t.deuda_id = d.id) AS cuotas,"
                " c.importe, c.vence_el, p.estado AS pago, p.pagado_el, p.registrado_por"
                " FROM cuota_deuda c JOIN deuda d ON d.id = c.deuda_id"
                " LEFT JOIN categoria cat ON cat.id = d.categoria_id"
                # Una cuota tiene a lo más un pago vigente: los devueltos no cuentan.
                " LEFT JOIN LATERAL (SELECT pago.estado, pago.pagado_el, pago.registrado_por"
                " FROM pago WHERE pago.deuda_id = c.deuda_id AND pago.cuota = c.numero"
                f" AND {PAGO_VIGENTE} ORDER BY pago.registrado_en DESC LIMIT 1) p ON true"
                " WHERE d.gerente_id = :gerente_id AND d.estado = 'registrada'"
                f" AND {condicion}"
                " ORDER BY c.vence_el, d.concepto, c.numero"
            ),
            parametros,
        ).all()
        return [
            CuotaReporte(
                deuda_id=f.deuda_id,
                concepto=f.concepto,
                categoria=f.categoria,
                cuota=f.cuota,
                cuotas=f.cuotas,
                importe=f.importe,
                vence_el=f.vence_el,
                estado=_estado(f.pago, f.vence_el, hoy),
                pagado_el=f.pagado_el,
                pagado_por=f.registrado_por,
            )
            for f in filas
        ]


class UnidadReportesSql:
    def __init__(self, motor: Engine, cifrador: CifradorDatos) -> None:
        self._motor = motor
        self._cifrador = cifrador

    def __enter__(self) -> Self:
        self._conexion = self._motor.connect()
        self._transaccion = self._conexion.begin()
        self.reportes = RepositorioReportesSql(self._conexion)
        self.cuentas = RepositorioCuentasSql(self._conexion, self._cifrador)
        return self

    def __exit__(
        self,
        tipo: type[BaseException] | None,
        error: BaseException | None,
        traza: TracebackType | None,
    ) -> None:
        # Solo lee: nada que confirmar.
        try:
            self._transaccion.rollback()
        finally:
            self._conexion.close()
