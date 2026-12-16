from datetime import datetime
from types import TracebackType
from typing import Protocol, Self
from uuid import UUID

from app.acceso.dominio.puertos import RegistroAuditoria
from app.proveedores.dominio.modelos import (
    CuentaBancaria,
    CuentaGuardada,
    DatosTarjeta,
    Proveedor,
    ProveedorDetectado,
    TarjetaGuardada,
    TarjetaVerificada,
)


class RepositorioProveedores(Protocol):
    def bloquear_espacio(self, gerente_id: UUID) -> bool:
        """Toma la fila del gerente: las altas del espacio se comprueban sin carreras."""
        ...

    def del_espacio(self, gerente_id: UUID, *, incluir_archivados: bool) -> list[Proveedor]: ...

    def por_id(self, gerente_id: UUID, proveedor_id: UUID) -> Proveedor | None: ...

    def por_ruc(self, gerente_id: UUID, huella: bytes) -> Proveedor | None:
        """El proveedor activo o archivado con esa huella de RUC."""
        ...

    def contar_activos(self, gerente_id: UUID) -> int: ...

    def agregar(self, proveedor: Proveedor, creado_por: UUID, huella: bytes) -> None: ...

    def guardar(self, proveedor: Proveedor, huella: bytes) -> None: ...

    def archivar(self, gerente_id: UUID, proveedor_id: UUID, ahora: datetime) -> None: ...


class RepositorioTarjetas(Protocol):
    def de(self, gerente_id: UUID) -> TarjetaGuardada | None: ...

    def numero(self, gerente_id: UUID) -> str | None:
        """El número completo, solo para mostrarlo tras volver a pedir la contraseña."""
        ...

    def guardar(
        self,
        gerente_id: UUID,
        tarjeta: DatosTarjeta,
        ahora: datetime,
        *,
        clave: str | None = None,
        verificada: TarjetaVerificada | None = None,
    ) -> None:
        """Sin clave se conserva la guardada. Sin verificación, queda sin verificar."""
        ...

    def eliminar(self, gerente_id: UUID) -> bool: ...


class VerificadorTarjetas(Protocol):
    def verificar_tarjeta(
        self, gerente_id: UUID, tarjeta: DatosTarjeta, clave: str | None
    ) -> TarjetaVerificada | None:
        """Comprueba en la banca por internet del gerente que la tarjeta es suya. `clave` es su
        clave de internet (sin ella, la que ya guardó). None si no hay servicio de pagos con qué
        verificar. Lanza TarjetaAjena si no es suya y VerificacionTarjetaFallida si no se pudo
        comprobar."""
        ...


class VerificadorCuentas(Protocol):
    def verificar_cuenta(self, gerente_id: UUID, cuenta: CuentaBancaria, clave: str | None) -> bool:
        """Comprueba en la banca por internet del gerente que la cuenta es suya. False si no se
        puede verificar (sin servicio de pagos, o un banco que no se maneja). Lanza CuentaAjena si
        no es suya y VerificacionCuentaFallida si no se pudo comprobar."""
        ...


class RepositorioCuentasPago(Protocol):
    def de(self, gerente_id: UUID) -> CuentaGuardada | None: ...

    def tiene_clave(self, gerente_id: UUID) -> bool: ...

    def guardar(
        self,
        gerente_id: UUID,
        cuenta: CuentaBancaria,
        clave: str | None,
        ahora: datetime,
        *,
        verificada: bool = False,
    ) -> None:
        """Sin clave se conserva la guardada, salvo que la cuenta ya no sea de un banco que se
        maneja desde el celular: entonces se borra."""
        ...

    def eliminar(self, gerente_id: UUID) -> bool: ...


class UnidadProveedores(Protocol):
    @property
    def proveedores(self) -> RepositorioProveedores: ...

    @property
    def tarjetas(self) -> RepositorioTarjetas: ...

    @property
    def cuentas_pago(self) -> RepositorioCuentasPago: ...

    @property
    def auditoria(self) -> RegistroAuditoria: ...

    def __enter__(self) -> Self: ...

    def __exit__(
        self,
        tipo: type[BaseException] | None,
        error: BaseException | None,
        traza: TracebackType | None,
    ) -> None: ...


class BuscadorProveedores(Protocol):
    def detectar(self, gerente_id: UUID, ruc: str | None) -> ProveedorDetectado | None:
        """El proveedor activo del espacio con ese RUC, si lo hay."""
        ...

    def por_id(self, gerente_id: UUID, proveedor_id: UUID) -> ProveedorDetectado | None:
        """El proveedor activo del espacio con ese id, si lo hay."""
        ...

    def activos(self, gerente_id: UUID) -> list[ProveedorDetectado]:
        """Los proveedores activos del espacio, para elegir a quién se le debe."""
        ...
