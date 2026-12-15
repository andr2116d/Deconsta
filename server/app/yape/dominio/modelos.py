"""Pagar con Yape desde Deconsta, solo en local.

El gerente registra sus billeteras digitales (Yape, Plin) en Pagos de la cuenta y nada más: la de
Yape con su clave. Quien paga es la asistente. Cuando la deuda la
cobra un proveedor registrado con Yape, la asistente la paga sin tocar el celular: Deconsta maneja
la app de Yape del celular del gerente, conectado por ADB a la PC donde corre la API. Entra con la
clave del gerente, busca el número del proveedor, escribe el importe de la cuota y la yapea. La
constancia de Yape se captura y entra como el voucher de la cuota; el pago queda confirmado, porque
el yapeo lo hizo Deconsta mismo.

Un yapeo mueve dinero de verdad, así que se cuida lo que no tiene vuelta atrás:

- Uno a la vez: solo hay un celular.
- Antes de enviar se comprueba que el número que muestra Yape es el del proveedor, que el importe
  escrito es el de la cuota y que no pasa el límite diario de Yape.
- Una cuota que ya se yapeó, o cuyo envío quedó en duda, no se vuelve a yapear desde Deconsta.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from uuid import UUID


class Paso(StrEnum):
    """Por dónde va el yapeo, en orden."""

    ABRIENDO = "abriendo"
    DESBLOQUEANDO = "desbloqueando"
    BUSCANDO = "buscando"
    IMPORTE = "importe"
    ENVIANDO = "enviando"
    CONSTANCIA = "constancia"
    SUBIENDO = "subiendo"
    LISTO = "listo"
    FALLIDO = "fallido"


class Envio(StrEnum):
    """Si el dinero salió. En duda: se tocó «Yapear» y Yape no mostró la constancia."""

    NO = "no"
    SI = "si"
    EN_DUDA = "en_duda"


# Con qué se paga, según lo que tiene el proveedor: su Yape (con la app de Yape), su Plin (desde
# BBVA) o su cuenta del BCP en soles (transferencia a terceros desde la app del BCP).
MEDIOS = {"yape": "Yape", "plin": "Plin", "bcp": "transferencia BCP"}


@dataclass(frozen=True)
class Destino:
    """A quién y cuánto se paga una cuota, y con qué medio («yape», «plin», «bcp»). `numero` es el
    celular de la billetera o el número de la cuenta. `titulares`: a nombre de quién puede estar la
    cuenta (razón social, nombre comercial, contacto), para comprobarlo antes de transferir."""

    deuda_id: UUID
    cuota: int
    concepto: str
    proveedor: str
    numero: str
    importe: Decimal
    billetera: str = "yape"
    titulares: tuple[str, ...] = ()

    @property
    def numero_visible(self) -> str:
        """Del celular, solo los tres últimos dígitos, como lo muestra Yape; de la cuenta, los
        cuatro últimos."""
        if self.billetera == "bcp":
            return f"Cta. •••• {self.numero[-4:]}"
        return f"*** *** {self.numero[-3:]}"

    @property
    def medio(self) -> str:
        return MEDIOS.get(self.billetera, self.billetera)


@dataclass(frozen=True)
class BilleteraGuardada:
    """Una billetera digital del gerente: su celular y si tiene clave (la clave nunca sale)."""

    tipo: str
    numero: str
    con_clave: bool
    registrada_en: datetime


@dataclass(frozen=True)
class TitularBilletera:
    """Lo que muestra Sip de un celular: su titular (None si no tiene billetera) y las billeteras
    a las que se le puede enviar («Yape», «Plin», «Bcp»…)."""

    nombre: str | None
    destinos: tuple[str, ...] = ()


@dataclass(frozen=True)
class Constancia:
    """Lo que la app mostró al terminar: la imagen (una captura, o la constancia que descarga el
    BCP), su formato («png», «jpg») y lo que se leyó de ella."""

    imagen: bytes
    destinatario: str | None = None
    importe: Decimal | None = None
    formato: str = "png"
    operacion: str | None = None


@dataclass
class Yapeo:
    id: UUID
    gerente_id: UUID
    usuario_id: UUID
    destino: Destino
    iniciado_en: datetime
    paso: Paso = Paso.ABRIENDO
    envio: Envio = Envio.NO
    destinatario: str | None = None
    comprobante_id: UUID | None = None
    pago_id: UUID | None = None
    # La captura queda en memoria si no se pudo subir como voucher: se descarga y se sube a mano.
    captura: bytes | None = None
    captura_formato: str = "png"
    operacion: str | None = None
    error_codigo: str | None = None
    error_mensaje: str | None = None
    avisos: list[str] = field(default_factory=list)
    terminado_en: datetime | None = None

    @property
    def terminado(self) -> bool:
        return self.paso in (Paso.LISTO, Paso.FALLIDO)

    def fallar(self, codigo: str, mensaje: str, ahora: datetime) -> None:
        self.paso = Paso.FALLIDO
        self.error_codigo = codigo
        self.error_mensaje = mensaje
        self.terminado_en = ahora


def clave_valida(clave: str, tipo: str = "yape") -> bool:
    """Yape: 6 dígitos. Plin vive en la app de cada banco: de 4 a 20 caracteres sin espacios."""
    patron = r"\d{6}" if tipo == "yape" else r"\S{4,20}"
    return re.fullmatch(patron, clave) is not None


def importe_para_yape(importe: Decimal) -> str:
    """Como se escribe en el campo de Yape: sin decimales si es entero, si no con dos."""
    centimos = importe.quantize(Decimal("0.01"))
    return f"{centimos:.0f}" if centimos == centimos.to_integral_value() else f"{centimos:.2f}"


def leer_importe(texto: str | None) -> Decimal | None:
    """El importe que Yape muestra («1», «12.50», «1,250.00», «1 soles»)."""
    limpio = re.sub(r"[^\d.]", "", (texto or "").replace(",", ""))
    try:
        return Decimal(limpio) if limpio else None
    except InvalidOperation:
        return None


def solo_digitos(texto: str | None) -> str:
    return re.sub(r"\D", "", texto or "")


def es_el_numero(descripcion: str | None, numero: str) -> bool:
    """Si el resultado de la búsqueda de Yape («Nicolás, 974 772 906, ») es ese celular."""
    grupos = re.findall(r"(?<!\d)9\d{2}\s?\d{3}\s?\d{3}(?!\d)", descripcion or "")
    return any(solo_digitos(g) == numero for g in grupos)


def importe_en_centimos(importe: Decimal) -> str:
    """Como se escribe en el campo de monto del BCP, que llena de derecha a izquierda como un
    cajero: «100» es S/ 1.00."""
    return str(int(importe.quantize(Decimal("0.01")) * 100))


# Lo que no distingue a un titular: formas societarias, artículos y palabras de cualquier empresa.
PALABRAS_COMUNES = frozenset(
    "s a c sa sac saa srl eirl e i r l de del la las los el y en sociedad anonima cerrada empresa "
    "individual responsabilidad limitada comercial inversiones corporacion grupo servicios "
    "negocios distribuidora importaciones representaciones peru cia compania".split()
)


def _palabras(texto: str) -> list[str]:
    sin_tildes = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.findall(r"[a-z0-9]+", sin_tildes.casefold())


def _significativas(texto: str) -> list[str]:
    palabras = _palabras(texto)
    propias = [p for p in palabras if p not in PALABRAS_COMUNES and len(p) >= 3]
    return propias or [p for p in palabras if len(p) >= 3]


def _parecidas(una: str, otra: str) -> bool:
    """Iguales, o una es el comienzo de la otra: los bancos recortan los nombres largos."""
    if una == otra:
        return True
    corta, larga = sorted((una, otra), key=len)
    return len(corta) >= 4 and larga.startswith(corta)


def titular_coincide(titular: str, nombres: tuple[str, ...]) -> bool:
    """Si el titular que muestra el banco («UTILES LA PIZARRA SAC», «Nicolas Romero C») es alguno
    de los nombres del proveedor. Cuentan las palabras propias del titular, sin formas societarias
    ni iniciales: deben estar en el nombre, hasta dos de ellas. «Inversiones Pérez» no pasa por
    «Inversiones Romero»."""
    propias = _significativas(titular)
    if not propias:
        return False
    for nombre in nombres:
        candidatas = _palabras(nombre)
        iguales = sum(any(_parecidas(p, c) for c in candidatas) for p in propias)
        if iguales >= min(2, len(propias)):
            return True
    return False
