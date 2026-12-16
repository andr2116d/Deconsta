"""Las billeteras digitales del gerente, cifradas: el celular de cada una y su clave en columna
aparte. Se guardan y se quitan con su auditoría en la misma transacción; solo `clave` lee la
clave, y solo la usa el yapeo."""

import json
from collections.abc import Callable
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Engine, Row, text

from app.acceso.dominio.modelos import Accion, EventoAuditoria
from app.acceso.dominio.puertos import UnidadDeTrabajo
from app.acceso.infraestructura.cifrado import CifradorDatos
from app.acceso.infraestructura.persistencia import RegistroAuditoriaSql
from app.proveedores.dominio.modelos import CuentaBancaria, TarjetaVerificada, es_bcp
from app.proveedores.infraestructura.persistencia import (
    contexto_cuenta_pago,
    contexto_tarjeta,
    cuenta_desde_json,
)
from app.yape.dominio.modelos import BilleteraGuardada
from app.yape.dominio.puertos import OrigenTarjeta


def contexto_billetera(campo: str, gerente_id: UUID, tipo: str) -> str:
    return f"billetera_pago.{campo}:{gerente_id}:{tipo}"


class BilleterasSql:
    def __init__(self, motor: Engine, cifrador: CifradorDatos) -> None:
        self._motor = motor
        self._cifrador = cifrador

    def listar(self, gerente_id: UUID) -> list[BilleteraGuardada]:
        with self._motor.connect() as conexion:
            filas = conexion.execute(
                text(
                    "SELECT tipo, numero_cifrado, clave_cifrada IS NOT NULL AS con_clave,"
                    " registrada_en FROM billetera_pago WHERE gerente_id = :gerente_id"
                    " ORDER BY tipo DESC"
                ),
                {"gerente_id": gerente_id},
            ).all()
        return [
            BilleteraGuardada(
                tipo=f.tipo,
                numero=self._cifrador.descifrar(
                    f.numero_cifrado, contexto_billetera("numero", gerente_id, f.tipo)
                ),
                con_clave=f.con_clave,
                registrada_en=f.registrada_en,
            )
            for f in filas
        ]

    def clave(self, gerente_id: UUID, tipo: str) -> str | None:
        with self._motor.connect() as conexion:
            cifrada = conexion.execute(
                text(
                    "SELECT clave_cifrada FROM billetera_pago"
                    " WHERE gerente_id = :gerente_id AND tipo = :tipo"
                ),
                {"gerente_id": gerente_id, "tipo": tipo},
            ).scalar_one_or_none()
        if not cifrada:
            return None
        return self._cifrador.descifrar(cifrada, contexto_billetera("clave", gerente_id, tipo))

    def guardar(
        self, gerente_id: UUID, tipo: str, numero: str, clave: str | None, ahora: datetime
    ) -> None:
        """Sin clave, se conserva la que ya tenía: cambiar el celular no obliga a reescribirla."""
        with self._motor.begin() as conexion:
            conexion.execute(
                text(
                    "INSERT INTO billetera_pago"
                    " (gerente_id, tipo, numero_cifrado, clave_cifrada, registrada_en)"
                    " VALUES (:gerente_id, :tipo, :numero, :clave, :ahora)"
                    " ON CONFLICT (gerente_id, tipo) DO UPDATE SET"
                    " numero_cifrado = excluded.numero_cifrado,"
                    " clave_cifrada ="
                    " COALESCE(excluded.clave_cifrada, billetera_pago.clave_cifrada),"
                    " registrada_en = excluded.registrada_en"
                ),
                {
                    "gerente_id": gerente_id,
                    "tipo": tipo,
                    "numero": self._cifrador.cifrar(
                        numero, contexto_billetera("numero", gerente_id, tipo)
                    ),
                    "clave": self._cifrador.cifrar(
                        clave, contexto_billetera("clave", gerente_id, tipo)
                    )
                    if clave
                    else None,
                    "ahora": ahora,
                },
            )
            RegistroAuditoriaSql(conexion).registrar(
                EventoAuditoria(
                    Accion.BILLETERA_REGISTRADA,
                    actor_id=gerente_id,
                    cuenta_id=gerente_id,
                    detalle={"tipo": tipo, "clave_cambiada": bool(clave)},
                )
            )

    def quitar(self, gerente_id: UUID, tipo: str) -> bool:
        with self._motor.begin() as conexion:
            quitada = conexion.execute(
                text("DELETE FROM billetera_pago WHERE gerente_id = :gerente_id AND tipo = :tipo"),
                {"gerente_id": gerente_id, "tipo": tipo},
            ).rowcount
            if quitada:
                RegistroAuditoriaSql(conexion).registrar(
                    EventoAuditoria(
                        Accion.BILLETERA_ELIMINADA,
                        actor_id=gerente_id,
                        cuenta_id=gerente_id,
                        detalle={"tipo": tipo},
                    )
                )
        return bool(quitada)


class CuentasBancoSql:
    """La cuenta bancaria del gerente y su clave de internet: solo la usa la transferencia."""

    def __init__(self, motor: Engine, cifrador: CifradorDatos) -> None:
        self._motor = motor
        self._cifrador = cifrador

    def _fila(self, gerente_id: UUID) -> Row[Any] | None:
        with self._motor.connect() as conexion:
            return conexion.execute(
                text(
                    "SELECT datos_cifrados, clave_cifrada FROM cuenta_pago"
                    " WHERE gerente_id = :gerente_id"
                ),
                {"gerente_id": gerente_id},
            ).first()

    def cuenta(self, gerente_id: UUID) -> CuentaBancaria | None:
        fila = self._fila(gerente_id)
        if fila is None:
            return None
        return cuenta_desde_json(
            self._cifrador.descifrar(fila.datos_cifrados, contexto_cuenta_pago(gerente_id))
        )

    def clave(self, gerente_id: UUID) -> str | None:
        fila = self._fila(gerente_id)
        if fila is None or not fila.clave_cifrada:
            return None
        return self._cifrador.descifrar(
            fila.clave_cifrada, contexto_cuenta_pago(gerente_id, "clave")
        )

    def clave_tarjeta(self, gerente_id: UUID) -> str | None:
        with self._motor.connect() as conexion:
            cifrada = conexion.execute(
                text("SELECT clave_cifrada FROM tarjeta_pago WHERE gerente_id = :gerente_id"),
                {"gerente_id": gerente_id},
            ).scalar_one_or_none()
        if not cifrada:
            return None
        return self._cifrador.descifrar(cifrada, contexto_tarjeta("clave", gerente_id))

    def tarjeta_registrada(self, gerente_id: UUID) -> bool:
        with self._motor.connect() as conexion:
            return (
                conexion.execute(
                    text("SELECT 1 FROM tarjeta_pago WHERE gerente_id = :gerente_id"),
                    {"gerente_id": gerente_id},
                ).first()
                is not None
            )

    def origen_tarjeta(self, gerente_id: UUID) -> OrigenTarjeta | None:
        with self._motor.connect() as conexion:
            cifrada = conexion.execute(
                text(
                    "SELECT verificacion_cifrada FROM tarjeta_pago"
                    " WHERE gerente_id = :gerente_id AND verificada_en IS NOT NULL"
                ),
                {"gerente_id": gerente_id},
            ).scalar_one_or_none()
        if not cifrada:
            return None
        datos = json.loads(
            self._cifrador.descifrar(cifrada, contexto_tarjeta("verificacion", gerente_id))
        )
        verificada = TarjetaVerificada(datos.get("cuenta_ultimos"), datos.get("cuenta_nombre"))
        if not verificada.cuenta_en_soles or verificada.cuenta_ultimos is None:
            return None
        cuenta = self.cuenta(gerente_id)
        clave = self.clave_tarjeta(gerente_id) or (
            self.clave(gerente_id) if cuenta is not None and es_bcp(cuenta.banco) else None
        )
        return OrigenTarjeta(verificada.cuenta_ultimos, clave) if clave else None


class NombresSql:
    """Nombres y apellidos del gerente (Mis datos), para comparar con el titular de su billetera."""

    def __init__(self, unidad: Callable[[], UnidadDeTrabajo]) -> None:
        self._unidad = unidad

    def nombre_completo(self, gerente_id: UUID) -> str | None:
        with self._unidad() as uow:
            ficha = uow.usuarios.ficha(gerente_id)
        if ficha is None:
            return None
        return f"{ficha.datos.nombres} {ficha.datos.apellidos}".strip() or None
