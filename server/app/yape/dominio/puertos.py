from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Literal, Protocol
from uuid import UUID

from app.proveedores.dominio.modelos import CuentaBancaria, TarjetaVerificada
from app.yape.dominio.modelos import (
    BilleteraGuardada,
    Constancia,
    Destino,
    Paso,
    TitularBilletera,
)


class CelularYape(Protocol):
    def conectado(self) -> bool:
        """Si hay un celular autorizado por ADB."""
        ...

    def yapear(
        self, numero: str, importe: Decimal, clave: str, avance: Callable[[Paso], None]
    ) -> Constancia:
        """Yapea el importe al número, entrando a Yape con la clave, y devuelve la constancia.
        Lanza FalloCelular si algo no sale como se espera, con `en_duda` si ya se tocó
        «Yapear»."""
        ...


class CelularPlin(Protocol):
    def conectado(self) -> bool: ...

    def plinear(
        self,
        numero: str,
        importe: Decimal,
        entidad: str,
        clave: str,
        pin: str,
        avance: Callable[[Paso], None],
    ) -> Constancia:
        """Envía el importe por Plin desde el banco del gerente a la billetera `entidad` del
        proveedor. `clave` entra al banco; `pin` desbloquea el celular."""
        ...


class CelularBcp(Protocol):
    def conectado(self) -> bool: ...

    def transferir(
        self,
        cuenta: str,
        importe: Decimal,
        titulares: tuple[str, ...],
        origen: str,
        clave: str,
        pin: str,
        avance: Callable[[Paso], None],
    ) -> Constancia:
        """Transfiere el importe a la cuenta del BCP del proveedor («A terceros BCP») desde la
        cuenta `origen` del gerente, si el titular que muestra el BCP es alguno de `titulares`.
        `clave` es la clave de internet; `pin` desbloquea el celular."""
        ...

    def verificar_tarjeta(
        self, numero: str, vence_mes: int, vence_anio: int, cvv: str, clave: str, pin: str
    ) -> TarjetaVerificada | None:
        """Busca la tarjeta entre las del titular de la banca por internet, sin mover dinero:
        primero por sus 4 últimos dígitos y solo en las que coinciden compara el número completo,
        el vencimiento y el código. None si no es suya. Lanza FalloCelular si no lo pudo leer."""
        ...

    def verificar_cuenta(self, numero: str, cci: str | None, clave: str, pin: str) -> str | None:
        """El nombre completo del titular de la banca si la cuenta está entre las suyas (mismo
        número y, si se dio, mismo CCI); None si no. Lanza FalloCelular si no lo pudo leer."""
        ...


class BuscadorDestinos(Protocol):
    def destinos(self, gerente_id: UUID, deuda_id: UUID, cuota: int | None) -> list[Destino]:
        """Cómo se puede pagar la cuota (o la primera sin pagar) al proveedor, en orden de
        preferencia: su billetera y luego su cuenta del BCP. Nunca vacía: lanza los errores de los
        pagos si la cuota no se paga y SinDestinoYape si el proveedor no tiene con qué cobrar."""
        ...

    def registro_bloqueado(self, usuario_id: UUID) -> bool:
        """Si la asistente tiene el registro de pagos en pausa: no se yapea lo que no podrá
        registrar."""
        ...


class Billeteras(Protocol):
    """Las billeteras digitales de cada gerente, cifradas; guardar y quitar dejan su auditoría."""

    def listar(self, gerente_id: UUID) -> list[BilleteraGuardada]: ...

    def clave(self, gerente_id: UUID, tipo: str) -> str | None: ...

    def guardar(
        self, gerente_id: UUID, tipo: str, numero: str, clave: str | None, ahora: datetime
    ) -> None: ...

    def quitar(self, gerente_id: UUID, tipo: str) -> bool: ...


class VerificadorBilleteras(Protocol):
    def titular_de(self, numero: str, pin: str) -> TitularBilletera:
        """A nombre de quién está la billetera del celular y a qué billeteras se le puede
        enviar, sin mover dinero. Lanza FalloCelular si no lo pudo leer."""
        ...


class NombresGerente(Protocol):
    def nombre_completo(self, gerente_id: UUID) -> str | None:
        """Nombres y apellidos de Mis datos."""
        ...


@dataclass(frozen=True)
class OrigenTarjeta:
    """La cuenta asociada a la tarjeta verificada del gerente (sus 4 últimos dígitos) y la clave
    de internet con la que se entra a su banco."""

    cuenta_ultimos: str
    clave: str


class CuentasBanco(Protocol):
    """La cuenta bancaria del gerente y su clave de internet, para transferir desde el celular;
    o, sin cuenta, la asociada a su tarjeta verificada."""

    def cuenta(self, gerente_id: UUID) -> CuentaBancaria | None: ...

    def clave(self, gerente_id: UUID) -> str | None: ...

    def clave_tarjeta(self, gerente_id: UUID) -> str | None:
        """La clave de internet guardada con la tarjeta."""
        ...

    def origen_tarjeta(self, gerente_id: UUID) -> OrigenTarjeta | None:
        """Si la tarjeta está verificada y asociada a una cuenta en soles, esa cuenta y la clave
        (la de la tarjeta o, si no tiene, la de la cuenta del BCP)."""
        ...

    def tarjeta_registrada(self, gerente_id: UUID) -> bool:
        """Si el gerente registró su tarjeta, verificada o no."""
        ...


@dataclass(frozen=True)
class Elemento:
    """Un elemento de la pantalla tal como se le muestra al guía: sin dígitos."""

    indice: int
    texto: str
    descripcion: str
    recurso: str
    clase: str


@dataclass(frozen=True)
class Indicacion:
    accion: Literal["tocar", "atras", "esperar"]
    indice: int | None
    motivo: str


class GuiaPantalla(Protocol):
    """Claude, para salir de una pantalla que el yapeo no reconoce. Se consulta lo menos posible
    y nunca después de tocar «Yapear»."""

    def indicar(self, objetivo: str, elementos: list[Elemento]) -> Indicacion | None: ...
