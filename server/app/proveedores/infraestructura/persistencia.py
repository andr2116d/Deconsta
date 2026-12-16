"""Proveedores y tarjeta en Postgres. Cada dato va cifrado con el contexto de su fila y su campo;
el RUC se busca por su huella HMAC."""

import json
from datetime import datetime
from decimal import Decimal
from types import TracebackType
from typing import Any, Self
from uuid import UUID

from sqlalchemy import Connection, Engine, Row, text

from app.acceso.infraestructura.cifrado import CifradorDatos
from app.acceso.infraestructura.persistencia import RegistroAuditoriaSql
from app.proveedores.dominio.modelos import (
    Billetera,
    CuentaBancaria,
    CuentaGuardada,
    DatosProveedor,
    DatosTarjeta,
    Moneda,
    PagoBilletera,
    Proveedor,
    ProveedorDetectado,
    TarjetaGuardada,
    TarjetaVerificada,
    TipoCuenta,
    es_bcp,
    huella_ruc,
    marca_de,
)

COLUMNAS = (
    "id, gerente_id, datos_cifrados, ruc_cifrado, billetera_cifrada, cuenta_cifrada,"
    " creado_en, actualizado_en, archivado_en"
)


def contexto(campo: str, fila: UUID) -> str:
    return f"proveedor.{campo}:{fila}"


def contexto_tarjeta(campo: str, gerente_id: UUID) -> str:
    return f"tarjeta_pago.{campo}:{gerente_id}"


class RepositorioProveedoresSql:
    def __init__(self, conexion: Connection, cifrador: CifradorDatos) -> None:
        self._conexion = conexion
        self._cifrador = cifrador

    def _cifrar(self, valor: object, campo: str, fila: UUID) -> bytes:
        return self._cifrador.cifrar(json.dumps(valor, ensure_ascii=False), contexto(campo, fila))

    def _descifrar(self, valor: bytes | None, campo: str, fila: UUID) -> Any:
        return json.loads(self._cifrador.descifrar(valor, contexto(campo, fila))) if valor else None

    def _proveedor(self, fila: Row[Any]) -> Proveedor:
        datos = self._descifrar(fila.datos_cifrados, "datos", fila.id)
        billetera = self._descifrar(fila.billetera_cifrada, "billetera", fila.id)
        cuenta = self._descifrar(fila.cuenta_cifrada, "cuenta", fila.id)
        return Proveedor(
            id=fila.id,
            gerente_id=fila.gerente_id,
            datos=DatosProveedor(
                razon_social=datos["razon_social"],
                ruc=self._descifrar(fila.ruc_cifrado, "ruc", fila.id),
                nombre_comercial=datos.get("nombre_comercial"),
                contacto=datos.get("contacto"),
                telefono=datos.get("telefono"),
                correo=datos.get("correo"),
                direccion=datos.get("direccion"),
                mora_diaria=Decimal(datos["mora_diaria"]) if datos.get("mora_diaria") else None,
                billetera=PagoBilletera(Billetera(billetera["tipo"]), billetera["numero"])
                if billetera
                else None,
                cuenta=CuentaBancaria(
                    cuenta["banco"],
                    TipoCuenta(cuenta["tipo"]),
                    Moneda(cuenta["moneda"]),
                    cuenta["numero"],
                    cuenta.get("cci"),
                )
                if cuenta
                else None,
            ),
            creado_en=fila.creado_en,
            actualizado_en=fila.actualizado_en,
            archivado_en=fila.archivado_en,
        )

    def _columnas(self, proveedor: Proveedor) -> dict[str, object]:
        d, fila = proveedor.datos, proveedor.id
        return {
            "datos": self._cifrar(
                {
                    "razon_social": d.razon_social,
                    "nombre_comercial": d.nombre_comercial,
                    "contacto": d.contacto,
                    "telefono": d.telefono,
                    "correo": d.correo,
                    "direccion": d.direccion,
                    "mora_diaria": str(d.mora_diaria) if d.mora_diaria else None,
                },
                "datos",
                fila,
            ),
            "ruc": self._cifrar(d.ruc, "ruc", fila),
            "billetera": self._cifrar(
                {"tipo": d.billetera.tipo.value, "numero": d.billetera.numero}, "billetera", fila
            )
            if d.billetera
            else None,
            "cuenta": self._cifrar(
                {
                    "banco": d.cuenta.banco,
                    "tipo": d.cuenta.tipo.value,
                    "moneda": d.cuenta.moneda.value,
                    "numero": d.cuenta.numero,
                    "cci": d.cuenta.cci,
                },
                "cuenta",
                fila,
            )
            if d.cuenta
            else None,
        }

    def bloquear_espacio(self, gerente_id: UUID) -> bool:
        fila = self._conexion.execute(
            text("SELECT id FROM usuario WHERE id = :id AND rol = 'gerente' FOR UPDATE"),
            {"id": gerente_id},
        ).first()
        return fila is not None

    def del_espacio(self, gerente_id: UUID, *, incluir_archivados: bool) -> list[Proveedor]:
        filtro = "" if incluir_archivados else " AND archivado_en IS NULL"
        filas = self._conexion.execute(
            text(f"SELECT {COLUMNAS} FROM proveedor WHERE gerente_id = :gerente_id{filtro}"),
            {"gerente_id": gerente_id},
        ).all()
        proveedores = [self._proveedor(f) for f in filas]
        # Ordenados por nombre ya descifrados: la base no puede ordenar lo cifrado.
        return sorted(proveedores, key=lambda p: p.nombre.casefold())

    def por_id(self, gerente_id: UUID, proveedor_id: UUID) -> Proveedor | None:
        fila = self._conexion.execute(
            text(f"SELECT {COLUMNAS} FROM proveedor WHERE gerente_id = :gerente_id AND id = :id"),
            {"gerente_id": gerente_id, "id": proveedor_id},
        ).first()
        return self._proveedor(fila) if fila else None

    def por_ruc(self, gerente_id: UUID, huella: bytes) -> Proveedor | None:
        fila = self._conexion.execute(
            text(
                f"SELECT {COLUMNAS} FROM proveedor"
                " WHERE gerente_id = :gerente_id AND ruc_huella = :huella"
            ),
            {"gerente_id": gerente_id, "huella": huella},
        ).first()
        return self._proveedor(fila) if fila else None

    def contar_activos(self, gerente_id: UUID) -> int:
        return int(
            self._conexion.execute(
                text(
                    "SELECT count(*) FROM proveedor"
                    " WHERE gerente_id = :gerente_id AND archivado_en IS NULL"
                ),
                {"gerente_id": gerente_id},
            ).scalar_one()
        )

    def agregar(self, proveedor: Proveedor, creado_por: UUID, huella: bytes) -> None:
        self._conexion.execute(
            text(
                "INSERT INTO proveedor (id, gerente_id, datos_cifrados, ruc_cifrado, ruc_huella,"
                " billetera_cifrada, cuenta_cifrada, creado_por, creado_en, actualizado_en)"
                " VALUES (:id, :gerente_id, :datos, :ruc, :huella, :billetera, :cuenta,"
                " :creado_por, :creado_en, :creado_en)"
            ),
            {
                "id": proveedor.id,
                "gerente_id": proveedor.gerente_id,
                "huella": huella,
                "creado_por": creado_por,
                "creado_en": proveedor.creado_en,
                **self._columnas(proveedor),
            },
        )

    def guardar(self, proveedor: Proveedor, huella: bytes) -> None:
        self._conexion.execute(
            text(
                "UPDATE proveedor SET datos_cifrados = :datos, ruc_cifrado = :ruc,"
                " ruc_huella = :huella, billetera_cifrada = :billetera, cuenta_cifrada = :cuenta,"
                " archivado_en = :archivado_en WHERE id = :id AND gerente_id = :gerente_id"
            ),
            {
                "id": proveedor.id,
                "gerente_id": proveedor.gerente_id,
                "huella": huella,
                "archivado_en": proveedor.archivado_en,
                **self._columnas(proveedor),
            },
        )

    def archivar(self, gerente_id: UUID, proveedor_id: UUID, ahora: datetime) -> None:
        self._conexion.execute(
            text(
                "UPDATE proveedor SET archivado_en = :ahora"
                " WHERE id = :id AND gerente_id = :gerente_id AND archivado_en IS NULL"
            ),
            {"id": proveedor_id, "gerente_id": gerente_id, "ahora": ahora},
        )


class RepositorioTarjetasSql:
    def __init__(self, conexion: Connection, cifrador: CifradorDatos) -> None:
        self._conexion = conexion
        self._cifrador = cifrador

    def _datos(self, gerente_id: UUID) -> dict[str, Any] | None:
        fila = self._conexion.execute(
            text(
                "SELECT datos_cifrados, registrada_en, verificada_en IS NOT NULL AS verificada,"
                " clave_cifrada IS NOT NULL AS con_clave FROM tarjeta_pago"
                " WHERE gerente_id = :gerente_id"
            ),
            {"gerente_id": gerente_id},
        ).first()
        if fila is None:
            return None
        datos: dict[str, Any] = json.loads(
            self._cifrador.descifrar(fila.datos_cifrados, contexto_tarjeta("datos", gerente_id))
        )
        datos["registrada_en"] = fila.registrada_en
        datos["verificada"] = fila.verificada
        datos["con_clave"] = fila.con_clave
        return datos

    def de(self, gerente_id: UUID) -> TarjetaGuardada | None:
        datos = self._datos(gerente_id)
        if datos is None:
            return None
        numero = str(datos["numero"])
        return TarjetaGuardada(
            marca=marca_de(numero),
            ultimos=numero[-4:],
            titular=datos["titular"],
            vence_mes=int(datos["vence_mes"]),
            vence_anio=int(datos["vence_anio"]),
            registrada_en=datos["registrada_en"],
            verificada=datos["verificada"],
            con_clave=datos["con_clave"],
        )

    def numero(self, gerente_id: UUID) -> str | None:
        datos = self._datos(gerente_id)
        return str(datos["numero"]) if datos else None

    def guardar(
        self,
        gerente_id: UUID,
        tarjeta: DatosTarjeta,
        ahora: datetime,
        *,
        clave: str | None = None,
        verificada: TarjetaVerificada | None = None,
    ) -> None:
        datos = json.dumps(
            {
                "numero": tarjeta.numero,
                "titular": tarjeta.titular,
                "vence_mes": tarjeta.vence_mes,
                "vence_anio": tarjeta.vence_anio,
            }
        )
        verificacion = (
            json.dumps(
                {
                    "cuenta_ultimos": verificada.cuenta_ultimos,
                    "cuenta_nombre": verificada.cuenta_nombre,
                }
            )
            if verificada
            else None
        )
        self._conexion.execute(
            text(
                "INSERT INTO tarjeta_pago (gerente_id, datos_cifrados, cvv_cifrado, clave_cifrada,"
                " verificacion_cifrada, verificada_en, registrada_en)"
                " VALUES (:gerente_id, :datos, :cvv, :clave, :verificacion, :verificada_en, :ahora)"
                " ON CONFLICT (gerente_id) DO UPDATE SET datos_cifrados = excluded.datos_cifrados,"
                " cvv_cifrado = excluded.cvv_cifrado,"
                " clave_cifrada = COALESCE(excluded.clave_cifrada, tarjeta_pago.clave_cifrada),"
                " verificacion_cifrada = excluded.verificacion_cifrada,"
                " verificada_en = excluded.verificada_en, registrada_en = excluded.registrada_en"
            ),
            {
                "gerente_id": gerente_id,
                "datos": self._cifrador.cifrar(datos, contexto_tarjeta("datos", gerente_id)),
                # Contexto propio: ninguna lectura de la tarjeta para mostrarla puede abrirlo.
                "cvv": self._cifrador.cifrar(tarjeta.cvv, contexto_tarjeta("cvv", gerente_id)),
                "clave": self._cifrador.cifrar(clave, contexto_tarjeta("clave", gerente_id))
                if clave
                else None,
                "verificacion": self._cifrador.cifrar(
                    verificacion, contexto_tarjeta("verificacion", gerente_id)
                )
                if verificacion
                else None,
                "verificada_en": ahora if verificada else None,
                "ahora": ahora,
            },
        )

    def eliminar(self, gerente_id: UUID) -> bool:
        resultado = self._conexion.execute(
            text("DELETE FROM tarjeta_pago WHERE gerente_id = :gerente_id"),
            {"gerente_id": gerente_id},
        )
        return bool(resultado.rowcount)


def contexto_cuenta_pago(gerente_id: UUID, campo: str = "datos") -> str:
    return f"cuenta_pago.{campo}:{gerente_id}"


def cuenta_desde_json(crudo: str) -> CuentaBancaria:
    datos: dict[str, Any] = json.loads(crudo)
    return CuentaBancaria(
        datos["banco"],
        TipoCuenta(datos["tipo"]),
        Moneda(datos["moneda"]),
        datos["numero"],
        datos.get("cci"),
    )


class RepositorioCuentasPagoSql:
    """La cuenta bancaria del gerente, cifrada con su fila como contexto. Su clave de internet va
    en columna aparte y con su propio contexto: aquí nunca se descifra."""

    def __init__(self, conexion: Connection, cifrador: CifradorDatos) -> None:
        self._conexion = conexion
        self._cifrador = cifrador

    def de(self, gerente_id: UUID) -> CuentaGuardada | None:
        fila = self._conexion.execute(
            text(
                "SELECT datos_cifrados, registrada_en, clave_cifrada IS NOT NULL AS con_clave,"
                " verificada_en IS NOT NULL AS verificada"
                " FROM cuenta_pago WHERE gerente_id = :gerente_id"
            ),
            {"gerente_id": gerente_id},
        ).first()
        if fila is None:
            return None
        cuenta = cuenta_desde_json(
            self._cifrador.descifrar(fila.datos_cifrados, contexto_cuenta_pago(gerente_id))
        )
        return CuentaGuardada(cuenta, fila.registrada_en, fila.con_clave, fila.verificada)

    def tiene_clave(self, gerente_id: UUID) -> bool:
        guardada = self.de(gerente_id)
        return guardada is not None and guardada.con_clave

    def guardar(
        self,
        gerente_id: UUID,
        cuenta: CuentaBancaria,
        clave: str | None,
        ahora: datetime,
        *,
        verificada: bool = False,
    ) -> None:
        datos = json.dumps(
            {
                "banco": cuenta.banco,
                "tipo": cuenta.tipo.value,
                "moneda": cuenta.moneda.value,
                "numero": cuenta.numero,
                "cci": cuenta.cci,
            }
        )
        # Sin clave nueva se conserva la guardada, salvo que la cuenta ya no sea del BCP.
        conservar = "cuenta_pago.clave_cifrada" if es_bcp(cuenta.banco) else "NULL"
        self._conexion.execute(
            text(
                "INSERT INTO cuenta_pago"
                " (gerente_id, datos_cifrados, clave_cifrada, verificada_en, registrada_en)"
                " VALUES (:gerente_id, :datos, :clave, :verificada_en, :ahora)"
                " ON CONFLICT (gerente_id) DO UPDATE SET datos_cifrados = excluded.datos_cifrados,"
                f" clave_cifrada = COALESCE(excluded.clave_cifrada, {conservar}),"
                " verificada_en = excluded.verificada_en, registrada_en = excluded.registrada_en"
            ),
            {
                "gerente_id": gerente_id,
                "datos": self._cifrador.cifrar(datos, contexto_cuenta_pago(gerente_id)),
                "clave": self._cifrador.cifrar(clave, contexto_cuenta_pago(gerente_id, "clave"))
                if clave and es_bcp(cuenta.banco)
                else None,
                "verificada_en": ahora if verificada else None,
                "ahora": ahora,
            },
        )

    def eliminar(self, gerente_id: UUID) -> bool:
        resultado = self._conexion.execute(
            text("DELETE FROM cuenta_pago WHERE gerente_id = :gerente_id"),
            {"gerente_id": gerente_id},
        )
        return bool(resultado.rowcount)


class UnidadProveedoresSql:
    def __init__(self, motor: Engine, cifrador: CifradorDatos) -> None:
        self._motor = motor
        self._cifrador = cifrador

    def __enter__(self) -> Self:
        self._conexion = self._motor.connect()
        self._transaccion = self._conexion.begin()
        self.proveedores = RepositorioProveedoresSql(self._conexion, self._cifrador)
        self.tarjetas = RepositorioTarjetasSql(self._conexion, self._cifrador)
        self.cuentas_pago = RepositorioCuentasPagoSql(self._conexion, self._cifrador)
        self.auditoria = RegistroAuditoriaSql(self._conexion)
        return self

    def __exit__(
        self,
        tipo: type[BaseException] | None,
        error: BaseException | None,
        traza: TracebackType | None,
    ) -> None:
        try:
            if tipo is None:
                self._transaccion.commit()
            else:
                self._transaccion.rollback()
        finally:
            self._conexion.close()


class BuscadorProveedoresSql:
    """Reconoce al proveedor por el RUC del emisor de un documento, sin descifrar los demás; o lo
    da por su id, o lista los activos para elegirlo al registrar una deuda."""

    def __init__(self, motor: Engine, cifrador: CifradorDatos) -> None:
        self._motor = motor
        self._cifrador = cifrador

    def detectar(self, gerente_id: UUID, ruc: str | None) -> ProveedorDetectado | None:
        if not ruc:
            return None
        huella = self._cifrador.huella(huella_ruc(ruc))
        with self._motor.connect() as conexion:
            proveedor = RepositorioProveedoresSql(conexion, self._cifrador).por_ruc(
                gerente_id, huella
            )
        if proveedor is None or proveedor.archivado_en is not None:
            return None
        return ProveedorDetectado(
            proveedor.id, proveedor.nombre, proveedor.datos.ruc, proveedor.datos.mora_diaria
        )

    def por_id(self, gerente_id: UUID, proveedor_id: UUID) -> ProveedorDetectado | None:
        with self._motor.connect() as conexion:
            proveedor = RepositorioProveedoresSql(conexion, self._cifrador).por_id(
                gerente_id, proveedor_id
            )
        if proveedor is None or proveedor.archivado_en is not None:
            return None
        return ProveedorDetectado(
            proveedor.id, proveedor.nombre, proveedor.datos.ruc, proveedor.datos.mora_diaria
        )

    def activos(self, gerente_id: UUID) -> list[ProveedorDetectado]:
        with self._motor.connect() as conexion:
            proveedores = RepositorioProveedoresSql(conexion, self._cifrador).del_espacio(
                gerente_id, incluir_archivados=False
            )
        return sorted(
            (
                ProveedorDetectado(p.id, p.nombre, p.datos.ruc, p.datos.mora_diaria)
                for p in proveedores
            ),
            key=lambda p: p.nombre.casefold(),
        )
