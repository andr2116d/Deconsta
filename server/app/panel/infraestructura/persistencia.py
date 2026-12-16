"""Consultas de Postgres para el panel. Solo lee. De lo cifrado, descifra solo el análisis del
documento de cada cuota por pagar, para decir quién la cobra."""

from datetime import date
from decimal import Decimal
from types import TracebackType
from typing import Any, Self
from uuid import UUID

from sqlalchemy import Connection, Engine, Row, text

from app.acceso.infraestructura.cifrado import CifradorDatos
from app.deudas.dominio.modelos import LugarPago
from app.deudas.dominio.mora import mora_al
from app.deudas.infraestructura.persistencia import PAGO_VIGENTE
from app.documentos.dominio.entidad import Entidad
from app.documentos.infraestructura.entidades import entidades_de
from app.documentos.infraestructura.persistencia import RepositorioCuentasSql
from app.panel.dominio.modelos import (
    CifrasMes,
    CuotaProxima,
    MoraPendiente,
    Pendiente,
    TipoPendiente,
)

CUOTAS = "FROM cuota_deuda c JOIN deuda d ON d.id = c.deuda_id"
# La cuota aún no tiene un pago vigente.
SIN_PAGO = (
    "NOT EXISTS (SELECT 1 FROM pago WHERE pago.deuda_id = c.deuda_id AND pago.cuota = c.numero"
    f" AND {PAGO_VIGENTE})"
)
# Las cuotas de las deudas registradas del espacio que faltan pagar.
POR_PAGAR = f"d.gerente_id = :gerente_id AND d.estado = 'registrada' AND {SIN_PAGO}"
COLUMNAS_CUOTA = """
    c.deuda_id, d.concepto, d.categoria_id, c.numero AS cuota,
    (SELECT count(*) FROM cuota_deuda t WHERE t.deuda_id = d.id) AS cuotas,
    c.importe, c.vence_el, d.lugares_pago, d.creado_en AS registrada_en,
    d.documento_id, doc.analisis_cifrado, d.proveedor_id, d.mora_diaria,
    pp.id AS pedido_id, pp.asistente_id AS pedido_a, pp.nota,
    (SELECT pago.motivo_decision FROM pago WHERE pago.deuda_id = c.deuda_id
        AND pago.cuota = c.numero AND pago.estado = 'devuelto'
        ORDER BY pago.decidido_en DESC NULLS LAST LIMIT 1) AS devuelta
"""
PEDIDO = """
    LEFT JOIN documento_deuda doc ON doc.id = d.documento_id
    LEFT JOIN pedido_pago pp ON pp.deuda_id = c.deuda_id AND pp.cuota = c.numero
        AND pp.retirado_en IS NULL
"""


def _cuota(fila: Row[Any], entidades: dict[UUID, Entidad], hoy: date) -> CuotaProxima:
    entidad = entidades.get(fila.deuda_id)
    mora = mora_al(fila.importe, fila.mora_diaria, fila.vence_el, hoy)
    return CuotaProxima(
        deuda_id=fila.deuda_id,
        concepto=fila.concepto,
        categoria_id=fila.categoria_id,
        cuota=fila.cuota,
        cuotas=fila.cuotas,
        importe=fila.importe,
        vence_el=fila.vence_el,
        lugares_pago=tuple(LugarPago(lugar) for lugar in fila.lugares_pago),
        pedido_id=fila.pedido_id,
        pedido_a=fila.pedido_a,
        nota=fila.nota,
        devuelta=fila.devuelta,
        registrada_en=fila.registrada_en,
        entidad=entidad.nombre if entidad else None,
        mora_diaria=fila.mora_diaria,
        mora=mora.importe,
        mora_dias=mora.dias,
        de_proveedor=bool(entidad and entidad.proveedor),
    )


class RepositorioPanelSql:
    def __init__(self, conexion: Connection, cifrador: CifradorDatos) -> None:
        self._conexion = conexion
        self._cifrador = cifrador

    def por_pagar(self, gerente_id: UUID, hoy: date, hasta: date) -> tuple[Decimal, int, int]:
        fila = self._conexion.execute(
            text(
                "SELECT coalesce(sum(c.importe), 0) AS importe, count(*) AS cuotas,"
                f" count(*) FILTER (WHERE c.vence_el < :hoy) AS vencidas {CUOTAS} WHERE {POR_PAGAR}"
                " AND c.vence_el <= :hasta"
            ),
            {"gerente_id": gerente_id, "hoy": hoy, "hasta": hasta},
        ).one()
        return fila.importe, fila.cuotas, fila.vencidas

    def pagado_entre(self, gerente_id: UUID, desde: date, hasta: date) -> tuple[Decimal, int]:
        fila = self._conexion.execute(
            text(
                "SELECT coalesce(sum(importe), 0) AS importe, count(*) AS pagos FROM pago"
                f" WHERE gerente_id = :gerente_id AND {PAGO_VIGENTE}"
                " AND pagado_el BETWEEN :desde AND :hasta"
            ),
            {"gerente_id": gerente_id, "desde": desde, "hasta": hasta},
        ).one()
        return fila.importe, fila.pagos

    def pendientes(self, gerente_id: UUID) -> list[Pendiente]:
        filas = self._conexion.execute(
            text(
                # Deudas que esperan su autorización o su visto bueno.
                "SELECT CASE WHEN d.estado = 'por_autorizar' THEN 'autorizar_deuda'"
                " ELSE 'revisar_deuda' END AS tipo, d.id, d.id AS deuda_id, d.concepto,"
                " d.importe, d.vence_el, d.registrada_por AS por, d.creado_en AS desde"
                " FROM deuda d WHERE d.gerente_id = :gerente_id"
                " AND (d.estado = 'por_autorizar' OR d.revision_pendiente)"
                " UNION ALL"
                " SELECT 'verificar_pago', p.id, p.deuda_id, d.concepto, p.importe, c.vence_el,"
                " p.registrado_por, p.registrado_en FROM pago p"
                " JOIN deuda d ON d.id = p.deuda_id"
                " JOIN cuota_deuda c ON c.deuda_id = p.deuda_id AND c.numero = p.cuota"
                " WHERE p.gerente_id = :gerente_id AND p.estado = 'por_verificar'"
                " UNION ALL"
                " SELECT 'aprobar_mora', m.id, m.deuda_id, d.concepto, m.importe, c.vence_el,"
                " m.declarada_por, m.declarada_en FROM mora m"
                " JOIN deuda d ON d.id = m.deuda_id"
                " JOIN cuota_deuda c ON c.deuda_id = m.deuda_id AND c.numero = m.cuota"
                " WHERE m.gerente_id = :gerente_id AND m.estado = 'por_aprobar'"
                " LIMIT 100"
            ),
            {"gerente_id": gerente_id},
        ).all()
        return [
            Pendiente(
                TipoPendiente(f.tipo),
                f.id,
                f.deuda_id,
                f.concepto,
                f.importe,
                f.vence_el,
                f.por,
                f.desde,
            )
            for f in filas
        ]

    def proximas(self, gerente_id: UUID, limite: int, hasta: date, hoy: date) -> list[CuotaProxima]:
        filas = self._conexion.execute(
            text(
                f"SELECT {COLUMNAS_CUOTA} {CUOTAS} {PEDIDO} WHERE {POR_PAGAR}"
                " AND c.vence_el <= :hasta ORDER BY c.vence_el, d.creado_en LIMIT :limite"
            ),
            {"gerente_id": gerente_id, "limite": limite, "hasta": hasta},
        ).all()
        entidades = entidades_de(self._conexion, self._cifrador, gerente_id, filas)
        return [_cuota(f, entidades, hoy) for f in filas]

    def moras_pendientes(self, gerente_id: UUID) -> list[MoraPendiente]:
        filas = self._conexion.execute(
            text(
                "SELECT p.id AS pago_id, p.deuda_id, d.concepto, d.categoria_id, p.cuota,"
                " (SELECT count(*) FROM cuota_deuda t WHERE t.deuda_id = d.id) AS cuotas,"
                " p.mora_pendiente, p.pagado_el FROM pago p JOIN deuda d ON d.id = p.deuda_id"
                " WHERE p.gerente_id = :gerente_id AND p.mora_pendiente > 0"
                " AND d.estado = 'registrada'"
                " AND p.estado IN ('por_verificar', 'confirmado')"
                " ORDER BY p.pagado_el, d.concepto LIMIT 100"
            ),
            {"gerente_id": gerente_id},
        ).all()
        return [
            MoraPendiente(
                f.pago_id,
                f.deuda_id,
                f.concepto,
                f.categoria_id,
                f.cuota,
                f.cuotas,
                f.mora_pendiente,
                f.pagado_el,
            )
            for f in filas
        ]

    def cifras_mes(self, gerente_id: UUID, desde: date, hasta: date, hoy: date) -> CifrasMes:
        estado = (
            "(SELECT pago.estado FROM pago WHERE pago.deuda_id = c.deuda_id"
            f" AND pago.cuota = c.numero AND {PAGO_VIGENTE} LIMIT 1)"
        )
        fila = self._conexion.execute(
            text(
                f"SELECT coalesce(sum(c.importe) FILTER (WHERE c.vence_el >= :desde), 0) AS total,"
                " coalesce(sum(c.importe) FILTER (WHERE c.vence_el >= :desde"
                " AND x.estado = 'confirmado'), 0) AS pagado,"
                " coalesce(sum(c.importe) FILTER (WHERE c.vence_el >= :desde"
                " AND x.estado = 'por_verificar'), 0) AS por_verificar,"
                " coalesce(sum(c.importe) FILTER (WHERE c.vence_el >= :desde"
                " AND x.estado IS NULL), 0) AS por_pagar,"
                " coalesce(sum(c.importe) FILTER (WHERE c.vence_el >= :desde AND c.vence_el < :hoy"
                " AND x.estado IS NULL), 0) AS vencido,"
                " coalesce(sum(c.importe) FILTER (WHERE c.vence_el < :desde"
                " AND x.estado IS NULL), 0) AS atrasado,"
                " count(*) FILTER (WHERE c.vence_el < :desde AND x.estado IS NULL)"
                " AS cuotas_atrasadas"
                f" {CUOTAS} CROSS JOIN LATERAL (SELECT {estado} AS estado) x"
                " WHERE d.gerente_id = :gerente_id AND d.estado = 'registrada'"
                " AND c.vence_el <= :hasta"
            ),
            {"gerente_id": gerente_id, "desde": desde, "hasta": hasta, "hoy": hoy},
        ).one()
        return CifrasMes(
            total=fila.total,
            pagado=fila.pagado,
            por_verificar=fila.por_verificar,
            por_pagar=fila.por_pagar,
            vencido=fila.vencido,
            atrasado=fila.atrasado,
            cuotas_atrasadas=int(fila.cuotas_atrasadas),
        )

    def devueltas(self, gerente_id: UUID) -> int:
        fila = self._conexion.execute(
            text(
                f"SELECT count(*) AS cuotas {CUOTAS} WHERE {POR_PAGAR}"
                " AND EXISTS (SELECT 1 FROM pago WHERE pago.deuda_id = c.deuda_id"
                " AND pago.cuota = c.numero"
                " AND pago.estado = 'devuelto')"
            ),
            {"gerente_id": gerente_id},
        ).one()
        return int(fila.cuotas)

    def en_espera_de(self, asistente_id: UUID) -> int:
        fila = self._conexion.execute(
            text(
                "SELECT (SELECT count(*) FROM deuda WHERE registrada_por = :id"
                " AND estado = 'por_autorizar')"
                " + (SELECT count(*) FROM pago WHERE registrado_por = :id"
                " AND estado = 'por_verificar')"
                " + (SELECT count(*) FROM mora WHERE declarada_por = :id"
                " AND estado = 'por_aprobar') AS total"
            ),
            {"id": asistente_id},
        ).one()
        return int(fila.total)

    def limite(self, gerente_id: UUID) -> Decimal | None:
        fila = self._conexion.execute(
            text("SELECT limite_importe FROM regla_autorizacion WHERE gerente_id = :gerente_id"),
            {"gerente_id": gerente_id},
        ).first()
        return fila.limite_importe if fila else None


class UnidadPanelSql:
    def __init__(self, motor: Engine, cifrador: CifradorDatos) -> None:
        self._motor = motor
        self._cifrador = cifrador

    def __enter__(self) -> Self:
        self._conexion = self._motor.connect()
        self._transaccion = self._conexion.begin()
        self.panel = RepositorioPanelSql(self._conexion, self._cifrador)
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
