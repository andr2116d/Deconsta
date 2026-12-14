from datetime import datetime
from types import TracebackType
from typing import Protocol, Self
from uuid import UUID

from app.acceso.dominio.puertos import RegistroAuditoria
from app.proveedores.dominio.modelos import (
    DatosTarjeta,
    Proveedor,
    ProveedorDetectado,
    TarjetaGuardada,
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

    def guardar(self, gerente_id: UUID, tarjeta: DatosTarjeta, ahora: datetime) -> None: ...

    def eliminar(self, gerente_id: UUID) -> bool: ...


class UnidadProveedores(Protocol):
    @property
    def proveedores(self) -> RepositorioProveedores: ...

    @property
    def tarjetas(self) -> RepositorioTarjetas: ...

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
