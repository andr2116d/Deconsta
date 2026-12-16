"""El modo prueba en Postgres: una fila por espacio mientras está activo."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import Engine, text

from app.acceso.dominio.modelos import Accion, EventoAuditoria
from app.acceso.infraestructura.persistencia import RegistroAuditoriaSql


class ModoPruebaSql:
    def __init__(self, motor: Engine) -> None:
        self._motor = motor

    def desde(self, gerente_id: UUID) -> datetime | None:
        with self._motor.connect() as conexion:
            fila = conexion.execute(
                text("SELECT activado_en FROM modo_prueba WHERE gerente_id = :id"),
                {"id": gerente_id},
            ).first()
        return fila.activado_en if fila else None

    def cambiar(self, gerente_id: UUID, activo: bool, por: UUID, ahora: datetime) -> None:
        with self._motor.begin() as conexion:
            if activo:
                cambio = conexion.execute(
                    text(
                        "INSERT INTO modo_prueba (gerente_id, activado_por, activado_en)"
                        " VALUES (:id, :por, :ahora) ON CONFLICT (gerente_id) DO NOTHING"
                    ),
                    {"id": gerente_id, "por": por, "ahora": ahora},
                )
            else:
                cambio = conexion.execute(
                    text("DELETE FROM modo_prueba WHERE gerente_id = :id"), {"id": gerente_id}
                )
            if cambio.rowcount:
                RegistroAuditoriaSql(conexion).registrar(
                    EventoAuditoria(
                        Accion.MODO_PRUEBA_ACTIVADO if activo else Accion.MODO_PRUEBA_APAGADO,
                        actor_id=por,
                        cuenta_id=gerente_id,
                    )
                )
