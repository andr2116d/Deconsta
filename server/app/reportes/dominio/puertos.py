from datetime import date
from types import TracebackType
from typing import Protocol, Self
from uuid import UUID

from app.documentos.dominio.puertos import RepositorioCuentas
from app.reportes.dominio.modelos import CuotaReporte


class RepositorioReportes(Protocol):
    def cuotas_entre(
        self, gerente_id: UUID, desde: date, hasta: date, hoy: date
    ) -> list[CuotaReporte]:
        """Las cuotas de las deudas registradas del espacio que vencen entre `desde` y `hasta`,
        con su estado a la fecha `hoy`, ordenadas por vencimiento y concepto."""
        ...


class UnidadReportes(Protocol):
    """Solo lectura: al salir se cierra la transacción."""

    @property
    def reportes(self) -> RepositorioReportes: ...

    @property
    def cuentas(self) -> RepositorioCuentas: ...

    def __enter__(self) -> Self: ...

    def __exit__(
        self,
        tipo: type[BaseException] | None,
        error: BaseException | None,
        traza: TracebackType | None,
    ) -> None: ...
