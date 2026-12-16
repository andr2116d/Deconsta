"""Proveedores del espacio y la tarjeta con la que el gerente les pagará.

Un proveedor es una empresa o persona a la que el espacio paga con factura: su razón social, su
RUC, cómo contactarla y cómo pagarle (su billetera digital y su cuenta bancaria). Al registrar una
deuda, si el RUC del emisor del documento es el de un proveedor registrado, se reconoce.

Todo se guarda cifrado. El RUC se busca por su huella HMAC, sin descifrarlo.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from email_validator import EmailNotValidError, validate_email

from app.deudas.dominio.mora import a_tasa, error_tasa
from app.proveedores.dominio.errores import DatosProveedorInvalidos, DatosTarjetaInvalidos

MAXIMO_PROVEEDORES_ACTIVOS = 200
LARGO_RAZON_SOCIAL = 120
LARGO_NOMBRE = 80
LARGO_DIRECCION = 160
PREFIJOS_RUC = ("10", "15", "16", "17", "20")
PESOS_RUC = (5, 4, 3, 2, 7, 6, 5, 4, 3, 2)


class Billetera(StrEnum):
    YAPE = "yape"
    PLIN = "plin"


class TipoCuenta(StrEnum):
    AHORROS = "ahorros"
    CORRIENTE = "corriente"


class Moneda(StrEnum):
    SOLES = "PEN"
    DOLARES = "USD"


def ruc_valido(ruc: str) -> bool:
    """11 dígitos, un prefijo de SUNAT y el dígito verificador (módulo 11)."""
    if not re.fullmatch(r"\d{11}", ruc) or ruc[:2] not in PREFIJOS_RUC:
        return False
    suma = sum(int(d) * p for d, p in zip(ruc[:10], PESOS_RUC, strict=True))
    verificador = (11 - suma % 11) % 10
    return verificador == int(ruc[10])


def solo_digitos(valor: str) -> str:
    return re.sub(r"[\s-]", "", valor)


def _texto(valor: str | None) -> str:
    limpio = unicodedata.normalize("NFC", valor or "")
    return " ".join(limpio.split())


@dataclass(frozen=True)
class PagoBilletera:
    tipo: Billetera
    # El celular afiliado: 9 dígitos que empiezan en 9.
    numero: str


@dataclass(frozen=True)
class CuentaBancaria:
    banco: str
    tipo: TipoCuenta
    moneda: Moneda
    numero: str
    # Código de cuenta interbancario: 20 dígitos.
    cci: str | None = None


# Los bancos cuya app Deconsta sabe manejar en el celular del gerente para pagar por transferencia.
NOMBRES_BCP = ("bcp", "banco de credito", "banco de credito del peru")
NOMBRES_BBVA = ("bbva", "bbva peru", "banco bbva", "bbva continental", "banco continental")


def _entidad(banco: str) -> str:
    sin_tildes = unicodedata.normalize("NFKD", banco).encode("ascii", "ignore").decode()
    return " ".join(sin_tildes.casefold().replace(".", " ").split())


def es_bcp(banco: str) -> bool:
    """Si la entidad es el BCP, se haya elegido de la lista («BCP») o escrito a mano."""
    return _entidad(banco) in NOMBRES_BCP


def es_bbva(banco: str) -> bool:
    return _entidad(banco) in NOMBRES_BBVA


def banco_del_gerente(banco: str) -> bool:
    """La cuenta del gerente es de un banco cuya app maneja el celular de pagos: BCP o BBVA. Las
    de los proveedores pueden ser de cualquier banco."""
    return es_bcp(banco) or es_bbva(banco)


def clave_internet_valida(clave: str) -> bool:
    """La clave de internet del BCP: 6 dígitos."""
    return re.fullmatch(r"\d{6}", clave) is not None


def validar_billetera(
    crudo: dict[str, object], errores: dict[str, str], prefijo: str = ""
) -> PagoBilletera | None:
    """Una billetera digital: Yape o Plin y su celular. Anota los errores con el prefijo."""
    numero = solo_digitos(str(crudo.get("numero") or ""))
    tipo = str(crudo.get("tipo") or "")
    if tipo not in Billetera:
        errores[f"{prefijo}tipo"] = "Elige Yape o Plin."
    if not re.fullmatch(r"9\d{8}", numero):
        errores[f"{prefijo}numero"] = "Escribe el celular de 9 dígitos que empieza en 9."
    if tipo in Billetera and re.fullmatch(r"9\d{8}", numero):
        return PagoBilletera(Billetera(tipo), numero)
    return None


def validar_cuenta(
    crudo: dict[str, object], errores: dict[str, str], prefijo: str = ""
) -> CuentaBancaria | None:
    """Una cuenta bancaria. Anota los errores con el prefijo."""
    banco = _texto(str(crudo.get("banco") or ""))
    tipo = str(crudo.get("tipo") or "")
    moneda = str(crudo.get("moneda") or "")
    numero = solo_digitos(str(crudo.get("numero") or ""))
    cci = solo_digitos(str(crudo.get("cci") or "")) or None
    antes = len(errores)
    if not banco or len(banco) > LARGO_NOMBRE:
        errores[f"{prefijo}banco"] = "Escribe el banco."
    if tipo not in TipoCuenta:
        errores[f"{prefijo}tipo"] = "Elige ahorros o corriente."
    if moneda not in Moneda:
        errores[f"{prefijo}moneda"] = "Elige soles o dólares."
    if not re.fullmatch(r"\d{6,20}", numero):
        errores[f"{prefijo}numero"] = "Escribe el número de cuenta: de 6 a 20 dígitos."
    if cci and not re.fullmatch(r"\d{20}", cci):
        errores[f"{prefijo}cci"] = "El CCI tiene 20 dígitos."
    if len(errores) > antes:
        return None
    return CuentaBancaria(banco, TipoCuenta(tipo), Moneda(moneda), numero, cci)


@dataclass(frozen=True)
class DatosProveedor:
    razon_social: str
    ruc: str
    nombre_comercial: str | None = None
    contacto: str | None = None
    telefono: str | None = None
    correo: str | None = None
    direccion: str | None = None
    billetera: PagoBilletera | None = None
    cuenta: CuentaBancaria | None = None
    # El porcentaje diario de mora que cobra (app.deudas.dominio.mora): se propone al registrarle
    # una deuda.
    mora_diaria: Decimal | None = None

    @classmethod
    def validar(cls, datos: dict[str, object]) -> "DatosProveedor":
        """Normaliza lo que envió el gerente y reúne todos los errores de una vez."""
        errores: dict[str, str] = {}

        def texto(campo: str, largo: int, obligatorio: bool = False) -> str | None:
            valor = _texto(str(datos.get(campo) or ""))
            if not valor:
                if obligatorio:
                    errores[campo] = "Este dato es obligatorio."
                return None
            if len(valor) > largo:
                errores[campo] = f"Usa como máximo {largo} caracteres."
            return valor

        razon_social = texto("razon_social", LARGO_RAZON_SOCIAL, obligatorio=True)
        ruc = solo_digitos(str(datos.get("ruc") or ""))
        if not ruc:
            errores["ruc"] = "Este dato es obligatorio."
        elif not ruc_valido(ruc):
            errores["ruc"] = "Revisa el RUC: tiene 11 dígitos y su último dígito no cuadra."
        telefono = solo_digitos(str(datos.get("telefono") or "")) or None
        if telefono and not re.fullmatch(r"\+?\d{6,15}", telefono):
            errores["telefono"] = "Escribe un teléfono de 6 a 15 dígitos."
        correo = _texto(str(datos.get("correo") or "")) or None
        if correo:
            try:
                correo = validate_email(correo, check_deliverability=False).normalized.lower()
            except EmailNotValidError:
                errores["correo"] = "Revisa el correo: necesita un usuario, la @ y un dominio."

        billetera = None
        crudo = datos.get("billetera")
        if isinstance(crudo, dict) and (crudo.get("numero") or crudo.get("tipo")):
            billetera = validar_billetera(crudo, errores, "billetera.")

        cuenta = None
        crudo = datos.get("cuenta")
        if isinstance(crudo, dict) and (crudo.get("numero") or crudo.get("banco")):
            cuenta = validar_cuenta(crudo, errores, "cuenta.")

        mora = str(datos.get("mora_diaria") or "")
        if mensaje := error_tasa(mora):
            errores["mora_diaria"] = mensaje

        nombre_comercial = texto("nombre_comercial", LARGO_RAZON_SOCIAL)
        contacto = texto("contacto", LARGO_NOMBRE)
        direccion = texto("direccion", LARGO_DIRECCION)
        if errores:
            raise DatosProveedorInvalidos(campos=errores)
        assert razon_social is not None
        return cls(
            razon_social=razon_social,
            ruc=ruc,
            nombre_comercial=nombre_comercial,
            contacto=contacto,
            telefono=telefono,
            correo=correo,
            direccion=direccion,
            billetera=billetera,
            cuenta=cuenta,
            mora_diaria=a_tasa(mora),
        )


@dataclass(frozen=True)
class Proveedor:
    id: UUID
    gerente_id: UUID
    datos: DatosProveedor
    creado_en: datetime
    actualizado_en: datetime
    archivado_en: datetime | None = None

    @property
    def nombre(self) -> str:
        return self.datos.nombre_comercial or self.datos.razon_social


@dataclass(frozen=True)
class ProveedorDetectado:
    """El proveedor registrado al que corresponde el RUC del emisor de un documento."""

    id: UUID
    nombre: str
    ruc: str
    mora_diaria: Decimal | None = None


def huella_ruc(ruc: str) -> str:
    """Lo que entra en la huella HMAC del RUC: separada de las demás huellas del sistema."""
    return f"proveedor-ruc:{ruc}"


def luhn_valido(numero: str) -> bool:
    total = 0
    for i, digito in enumerate(reversed(numero)):
        valor = int(digito)
        if i % 2 == 1:
            valor *= 2
            if valor > 9:
                valor -= 9
        total += valor
    return total % 10 == 0


def marca_de(numero: str) -> str:
    if numero.startswith("4"):
        return "visa"
    if re.match(r"^(5[1-5]|2(2[2-9]|[3-6]\d|7[01]|720))", numero):
        return "mastercard"
    if re.match(r"^3[47]", numero):
        return "amex"
    if re.match(r"^3(0[0-5]|[68])", numero):
        return "diners"
    return "otra"


@dataclass(frozen=True)
class DatosTarjeta:
    numero: str
    titular: str
    vence_mes: int
    vence_anio: int
    cvv: str = field(repr=False)

    @property
    def marca(self) -> str:
        return marca_de(self.numero)

    @property
    def ultimos(self) -> str:
        return self.numero[-4:]

    @classmethod
    def validar(cls, datos: dict[str, object], hoy: date) -> "DatosTarjeta":
        errores: dict[str, str] = {}
        numero = solo_digitos(str(datos.get("numero") or ""))
        if not re.fullmatch(r"\d{13,19}", numero) or not luhn_valido(numero):
            errores["numero"] = "Revisa el número de la tarjeta."
        titular = _texto(str(datos.get("titular") or ""))
        if not titular or len(titular) > LARGO_NOMBRE:
            errores["titular"] = "Escribe el nombre como aparece en la tarjeta."
        try:
            mes = int(str(datos.get("vence_mes") or "0"))
            anio = int(str(datos.get("vence_anio") or "0"))
        except ValueError:
            mes, anio = 0, 0
        if anio < 100:
            anio += 2000
        if not 1 <= mes <= 12 or (anio, mes) < (hoy.year, hoy.month) or anio > hoy.year + 20:
            errores["vence"] = "Revisa el vencimiento: mes y año, y que no haya pasado."
        cvv = str(datos.get("cvv") or "")
        largo_cvv = 4 if marca_de(numero) == "amex" else 3
        if not re.fullmatch(rf"\d{{{largo_cvv}}}", cvv):
            errores["cvv"] = f"El código de seguridad tiene {largo_cvv} dígitos."
        if errores:
            raise DatosTarjetaInvalidos(campos=errores)
        return cls(numero, titular, mes, anio, cvv)


@dataclass(frozen=True)
class CuentaGuardada:
    """La cuenta bancaria del gerente, con la fecha en que la registró y si guarda su clave de
    internet (la clave nunca sale)."""

    cuenta: CuentaBancaria
    registrada_en: datetime
    con_clave: bool = False
    # Si el servicio de pagos comprobó que está a nombre del gerente.
    verificada: bool = False


@dataclass(frozen=True)
class TarjetaVerificada:
    """La tarjeta está entre las del gerente en su banca por internet, con el mismo número,
    vencimiento y código. Si es de débito, la cuenta a la que está asociada (sus 4 últimos dígitos
    y su nombre, «Cuenta Digital Soles»): de ella salen las transferencias."""

    cuenta_ultimos: str | None = None
    cuenta_nombre: str | None = None
    # El nombre completo del titular de la banca, para compararlo con el del gerente. No se guarda.
    titular: str | None = None

    @property
    def cuenta_en_soles(self) -> bool:
        nombre = _entidad(self.cuenta_nombre or "")
        return self.cuenta_ultimos is not None and "dolar" not in nombre


@dataclass(frozen=True)
class TarjetaGuardada:
    """Lo que se muestra de la tarjeta: nunca el número completo ni el código de seguridad."""

    marca: str
    ultimos: str
    titular: str
    vence_mes: int
    vence_anio: int
    registrada_en: datetime
    # Si el servicio de pagos comprobó que está a nombre del gerente.
    verificada: bool = False
    # Si guarda la clave de internet con la que se verificó (la clave nunca sale).
    con_clave: bool = False
