"""Transferencias a cuentas del BCP desde la app del BCP del gerente, manejada por ADB.

El celular se prepara como para cualquier método (`android.py`). Luego se abre el BCP y se quita lo
que estorbe: el aviso de las opciones de desarrollador («Omitir»: ADB las necesita), la huella del
sistema y la calificación de Google Play («Ahora no»). Se entra con la clave de internet (una sola
vez: el BCP la bloquea tras varios intentos fallidos) y se va a «Transferir dinero» → «A terceros
BCP»: el número de la cuenta del proveedor, «Continuar» y la pantalla del monto, donde el BCP
muestra a nombre de quién está la cuenta.

Antes de transferir se comprueba todo lo que no tiene vuelta atrás, porque «Realizar
transferencia» envía el dinero sin otra confirmación:

- el titular que muestra el BCP es el proveedor (su razón social, su nombre comercial o su
  contacto), no otra persona: así un número mal registrado no le paga a un extraño;
- el número de cuenta, si el BCP lo muestra, es el del proveedor;
- el monto escrito es el de la cuota y el BCP no avisa de saldo insuficiente ni de un límite.

Si el BCP pide el Token Digital, se valida solo en la misma app: se avanza con «Siguiente». La
constancia es la que descarga el BCP («Descargar» → «Guardar» en Descargas): un JPG limpio con el
número de operación, que se trae del celular y se borra de él. Si no se puede descargar, se captura
la pantalla.
"""

import logging
import re
import time
from collections.abc import Callable
from decimal import Decimal

from app.yape.dominio.errores import FalloCelular
from app.yape.dominio.modelos import (
    Constancia,
    Paso,
    importe_en_centimos,
    leer_importe,
    solo_digitos,
    titular_coincide,
)
from app.yape.dominio.puertos import GuiaPantalla
from app.yape.infraestructura.android import (
    ESPERA_ANTES_DE_AYUDA,
    Android,
    Ejecutor,
    Nodo,
    Pantalla,
    ejecutar_adb,
)

logger = logging.getLogger(__name__)

PAQUETE_BCP = "com.bcp.bank.bcp"
DESCARGAS = "/sdcard/Download"
# El diálogo de Android para guardar un archivo.
NOMBRE_ARCHIVO = "android:id/title"
GUARDAR_ARCHIVO = "android:id/button1"
ARCHIVO_CONSTANCIA = re.compile(r"[\w.-]+\.(jpe?g|png|pdf)", re.IGNORECASE)

TEXTOS_CLAVE_ERRADA = (
    "clave incorrecta",
    "clave es incorrecta",
    "clave de internet incorrecta",
    "datos incorrectos",
    "datos ingresados no son correctos",
)
TEXTOS_SALDO = ("saldo insuficiente", "no tienes saldo", "saldo suficiente")
# Solo avisos: la pantalla del monto puede mostrar el límite diario como dato.
TEXTOS_LIMITE = ("excede", "supera el")
TEXTOS_CUENTA_ERRADA = (
    "no existe",
    "no es válid",
    "no es valid",
    "inválid",
    "invalid",
    "verifica el número",
    "verifica la cuenta",
    "no pudimos encontrar",
    "cuenta no",
)
# El Token Digital se valida solo en la app del BCP: se avanza con su botón.
BOTONES_TOKEN = ("siguiente", "continuar", "confirmar", "aceptar")
MAXIMO_PASOS_TOKEN = 4
TEXTOS_ERROR = ("lo sentimos", "no pudimos", "no se pudo", "ocurrió un error", "inténtalo")


def _etiqueta(nodo: Nodo) -> str:
    """El texto o la descripción, con los saltos de línea como espacios: el BCP parte sus
    etiquetas («A terceros\nBCP»)."""
    return " ".join((nodo.texto or nodo.descripcion).split())


class PantallaBcp(Pantalla):
    """Las pantallas del BCP que reconoce el flujo. Es una app nativa: el árbol solo tiene la
    pantalla de arriba, salvo el ingreso, que es una vista web."""

    def ids(self, nombre: str) -> list[Nodo]:
        """Los nodos con ese id, sea cual sea el paquete de la librería que lo pinta."""
        return [n for n in self.nodos if n.recurso.endswith(f":id/{nombre}")]

    def id(self, nombre: str) -> Nodo | None:
        return next(iter(self.ids(nombre)), None)

    def etiqueta(self, valor: str) -> Nodo | None:
        return next((n for n in self.nodos if _etiqueta(n) == valor), None)

    def alguno(self, textos: tuple[str, ...]) -> str | None:
        """El primer texto de la pantalla que contiene alguno de esos textos."""
        for nodo in self.nodos:
            etiqueta = _etiqueta(nodo)
            if any(t in etiqueta.casefold() for t in textos):
                return etiqueta
        return None

    def campo_en(self, nombre: str) -> Nodo | None:
        """El campo de texto con ese id, o el primero dentro de él."""
        for i, nodo in enumerate(self.nodos):
            if nodo.recurso.endswith(f":id/{nombre}"):
                if nodo.clase == "EditText":
                    return nodo
                x1, y1, x2, y2 = nodo.limites
                return next(
                    (
                        n
                        for n in self.nodos[i + 1 :]
                        if n.clase == "EditText"
                        and x1 <= n.centro[0] <= x2
                        and y1 <= n.centro[1] <= y2
                    ),
                    None,
                )
        return None

    @property
    def de_bcp(self) -> bool:
        return self.de(PAQUETE_BCP)

    # Lo que estorba

    @property
    def estorbo(self) -> Nodo | None:
        """Lo que tapa el flujo y se quita sin pensarlo: el aviso de las opciones de desarrollador
        y la calificación de Google Play."""
        return self.id("developerModeRetryBCPButtonRectangle") or next(
            (n for n in self.nodos if _etiqueta(n).casefold() == "ahora no"), None
        )

    # Ingreso

    @property
    def previa_al_ingreso(self) -> Nodo | None:
        """«Ingresar Clave de internet»: abre el ingreso."""
        return next(
            (
                n
                for n in self.nodos
                if _etiqueta(n).casefold().startswith("ingresar")
                and "clave" in _etiqueta(n).casefold()
            ),
            None,
        )

    @property
    def campo_clave(self) -> Nodo | None:
        """El ingreso es una vista web: el campo de la clave y «Continuar»."""
        if self.inicio or self.ids("transferThirdPartyInputNumberBCPInput"):
            return None
        campo = next((n for n in self.nodos if n.clase == "EditText"), None)
        hay_boton = any(_etiqueta(n) in ("Continuar", "Ingresar") for n in self.nodos)
        return campo if campo and hay_boton else None

    @property
    def boton_ingreso(self) -> Nodo | None:
        """Se habilita al escribir la clave."""
        return next(
            (n for n in self.nodos if _etiqueta(n) in ("Continuar", "Ingresar") and n.habilitado),
            None,
        )

    @property
    def clave_rechazada(self) -> str | None:
        return self.alguno(TEXTOS_CLAVE_ERRADA) or self.alguno(("bloquead",))

    @property
    def inicio(self) -> bool:
        return self.descripcion("Transferir dinero") is not None or (
            self.etiqueta("Transferir dinero") is not None
            and self.etiqueta("Yapear a celular") is not None
        )

    # Transferencia a terceros

    @property
    def transferir(self) -> Nodo | None:
        return self.descripcion("Transferir dinero") or self.etiqueta("Transferir dinero")

    @property
    def a_terceros(self) -> Nodo | None:
        return next(
            (n for n in self.nodos if _etiqueta(n).casefold().startswith("a terceros bcp")), None
        )

    @property
    def campo_cuenta(self) -> Nodo | None:
        return self.campo_en("transferThirdPartyInputNumberBCPInput")

    @property
    def continuar_cuenta(self) -> Nodo | None:
        boton = self.id("transferThirdPartyInputContinueBCPButton")
        return boton if boton and boton.habilitado else None

    @property
    def campo_monto(self) -> Nodo | None:
        return self.campo_en("BCPAtmAmountEditText")

    @property
    def titular(self) -> str | None:
        """A nombre de quién está la cuenta: el título de la cabecera de la cuenta destino."""
        for i, nodo in enumerate(self.nodos):
            if nodo.recurso.endswith(":id/subAccountHeader"):
                return next(
                    (
                        _etiqueta(n)
                        for n in self.nodos[i + 1 :]
                        if n.recurso.endswith(":id/titleTextView") and n.texto.strip()
                    ),
                    None,
                )
        return None

    def _de_la_cuenta_origen(self, recurso: str) -> str | None:
        """Un dato de la tarjeta «Desde»: la cuenta del gerente de la que sale el dinero."""
        for i, nodo in enumerate(self.nodos):
            if nodo.recurso.endswith(":id/layoutAccountSelectionSourceBCPCardAccount"):
                x1, y1, x2, y2 = nodo.limites
                return next(
                    (
                        _etiqueta(n)
                        for n in self.nodos[i + 1 :]
                        if n.recurso.endswith(f":id/{recurso}")
                        and x1 <= n.centro[0] <= x2
                        and y1 <= n.centro[1] <= y2
                    ),
                    None,
                )
        return None

    @property
    def origen(self) -> str | None:
        """Los últimos dígitos de la cuenta de origen («**** 9091» → «9091»)."""
        return solo_digitos(self._de_la_cuenta_origen("subTitleTextView")) or None

    @property
    def saldo_origen(self) -> Decimal | None:
        return leer_importe(self._de_la_cuenta_origen("amountTextView"))

    def cuentas_visibles(self) -> set[str]:
        """Los números de cuenta completos que muestra la pantalla (13 o 14 dígitos, con o sin
        guiones)."""
        return {
            digitos
            for n in self.nodos
            for grupo in re.findall(r"\d[\d -]{11,20}\d", _etiqueta(n))
            if 13 <= len(digitos := solo_digitos(grupo)) <= 14
        }

    @property
    def boton_transferir(self) -> Nodo | None:
        boton = self.id("bcpButton")
        if boton is None or not self.contiene("Realizar transferencia"):
            return None
        return boton

    @property
    def exito(self) -> bool:
        return self.contiene("Transferencia exitosa") or bool(
            self.ids("transferThirdPartySummaryReceiverTitleTextView")
        )

    @property
    def pide_token(self) -> bool:
        return self.contiene("token")

    @property
    def avanzar_token(self) -> Nodo | None:
        """En la pantalla del Token, el botón que avanza («Siguiente», «Continuar»…)."""
        return next(
            (
                n
                for n in reversed(self.nodos)
                if _etiqueta(n).casefold() in BOTONES_TOKEN and n.habilitado
            ),
            None,
        )

    @property
    def operacion(self) -> str | None:
        nodo = self.id("firstFieldRightOLLabelAmount")
        return nodo.texto.strip() if nodo and nodo.texto.strip() else None

    @property
    def importe_enviado(self) -> Decimal | None:
        return next(
            (leer_importe(_etiqueta(n)) for n in self.nodos if _etiqueta(n).startswith("S/")),
            None,
        )


class CelularBcp(Android[PantallaBcp]):
    def __init__(
        self,
        *,
        adb: str = "adb",
        serial: str | None = None,
        ejecutor: Ejecutor = ejecutar_adb,
        pausa: Callable[[float], None] = time.sleep,
        reloj: Callable[[], float] = time.monotonic,
        simulacro: bool = False,
        guia: GuiaPantalla | None = None,
    ) -> None:
        super().__init__(
            PantallaBcp,
            adb=adb,
            serial=serial,
            ejecutor=ejecutor,
            pausa=pausa,
            reloj=reloj,
            guia=guia,
        )
        # Recorre todo y se detiene justo antes de «Realizar transferencia»: para probar sin
        # enviar dinero.
        self._simulacro = simulacro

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
        """Transfiere el importe a la cuenta del BCP del proveedor, si está a nombre de alguno de
        `titulares`, desde la cuenta `origen` del gerente. `clave` es su clave de internet; `pin`
        desbloquea el celular. Si algo falla antes de enviar, el BCP se cierra."""
        try:
            return self._transferir(cuenta, importe, titulares, origen, clave, pin, avance)
        except FalloCelular:
            if not self._enviando:
                self._cerrar_bcp()
            raise

    def _cerrar_bcp(self) -> None:
        try:
            self._shell("am", "force-stop", PAQUETE_BCP)
        except FalloCelular:
            pass

    def _transferir(
        self,
        cuenta: str,
        importe: Decimal,
        titulares: tuple[str, ...],
        origen: str,
        clave: str,
        pin: str,
        avance: Callable[[Paso], None],
    ) -> Constancia:
        avance(Paso.ABRIENDO)
        self._exigir_conectado()
        self._empezar()
        self._preparar(pin, PAQUETE_BCP)
        self._abrir(
            PAQUETE_BCP,
            lambda p: p.de_bcp,
            "BCP_NO_ABRIO",
            "El BCP no se abrió. Revisa la pantalla del celular y vuelve a intentarlo.",
        )
        avance(Paso.DESBLOQUEANDO)
        self._ingresar(clave)
        avance(Paso.BUSCANDO)
        self._ir_a_terceros()
        titular = self._escribir_cuenta(cuenta, titulares)
        avance(Paso.IMPORTE)
        self._verificar_origen(origen, importe)
        self._escribir_monto(importe)
        avance(Paso.ENVIANDO)
        self._realizar()
        avance(Paso.CONSTANCIA)
        return self._constancia(titular, importe)

    # Lo que estorba, en cualquier paso

    def _pantalla(self) -> PantallaBcp:
        """Cada lectura quita primero lo que estorba (opciones de desarrollador, calificación)."""
        pantalla = super()._pantalla()
        for _ in range(3):
            estorbo = pantalla.estorbo
            if estorbo is None:
                break
            logger.info("BCP: se quitó «%s»", _etiqueta(estorbo))
            self._tocar(estorbo)
            self._pausa(1.0)
            pantalla = super()._pantalla()
        return pantalla

    def _fallar_sin_envio(self, codigo: str, mensaje: str) -> FalloCelular:
        """Cierra el BCP, para no dejar una operación a medias, y devuelve el error."""
        self._cerrar_bcp()
        return FalloCelular(codigo, mensaje)

    # Ingreso

    def _ingresar(self, clave: str) -> None:
        """Cancela la huella, entra con la clave una sola vez y llega al inicio del BCP."""
        escrita = False
        limite = self._reloj() + 60
        ayuda = self._reloj() + ESPERA_ANTES_DE_AYUDA
        while self._reloj() < limite:
            pantalla = self._pantalla()
            if escrita and (rechazo := pantalla.clave_rechazada):
                raise self._fallar_sin_envio(
                    "CLAVE_RECHAZADA",
                    "El BCP no aceptó la clave de internet que configuró el gerente "
                    f"(«{rechazo}»). Que la revise; no la volvimos a intentar para que el BCP no "
                    "la bloquee.",
                )
            if self._cancelar_huella(pantalla):
                pass
            elif pantalla.inicio:
                return
            elif (campo := pantalla.campo_clave) is not None and not escrita:
                if not clave:
                    raise FalloCelular(
                        "SIN_CLAVE",
                        "El BCP pide la clave de internet y el gerente no la configuró.",
                    )
                self._tocar(campo)
                self._pausa(0.5)
                self._escribir(clave)
                self._pausa(0.6)
                self._ocultar_teclado()
                entrar = self._esperar(
                    lambda p: p.boton_ingreso,
                    6,
                    "BCP_NO_INGRESO",
                    "El BCP no tomó la clave de internet.",
                )
                self._tocar(entrar)
                escrita = True
                limite = self._reloj() + 40
            elif (previa := pantalla.previa_al_ingreso) is not None and not escrita:
                self._tocar(previa)
            elif pantalla.cargando:
                ayuda = self._reloj() + ESPERA_ANTES_DE_AYUDA
            elif self._reloj() >= ayuda:
                self._auxilio("Llegar al ingreso del BCP o a su pantalla de inicio", pantalla)
                ayuda = self._reloj() + ESPERA_ANTES_DE_AYUDA
            self._pausa(0.8)
        raise FalloCelular("BCP_NO_INGRESO", "El BCP no llegó a su pantalla de inicio.")

    # A terceros BCP

    def _ir_a_terceros(self) -> None:
        transferir = self._esperar(
            lambda p: p.transferir,
            15,
            "BCP_SIN_TRANSFERIR",
            "El BCP no muestra «Transferir dinero».",
            objetivo="Llegar al inicio del BCP, donde está «Transferir dinero»",
        )
        self._tocar(transferir)
        terceros = self._esperar(
            lambda p: p.a_terceros,
            20,
            "BCP_SIN_TERCEROS",
            "El BCP no mostró «A terceros BCP».",
            objetivo="Llegar a las opciones de «Transferir dinero», donde está «A terceros BCP»",
        )
        self._tocar(terceros)

    def _escribir_cuenta(self, cuenta: str, titulares: tuple[str, ...]) -> str:
        """El número de la cuenta del proveedor y «Continuar». En la pantalla del monto, el BCP
        muestra a nombre de quién está: debe ser el proveedor. Devuelve el titular."""
        campo = self._esperar(
            lambda p: p.campo_cuenta,
            20,
            "BCP_SIN_CUENTA",
            "El BCP no mostró el campo de la cuenta: no se envió nada.",
        )
        self._tocar(campo)
        self._pausa(0.5)
        self._escribir(cuenta)
        self._pausa(0.8)
        self._ocultar_teclado()
        # Que la pantalla termine de acomodarse sin el teclado antes de buscar «Continuar».
        self._pausa(1.0)
        pantalla = self._pantalla()
        escrita = solo_digitos(pantalla.campo_cuenta.texto if pantalla.campo_cuenta else "")
        if escrita != cuenta:
            raise self._fallar_sin_envio(
                "CUENTA_NO_ESCRITA",
                f"El BCP no tomó la cuenta que termina en {cuenta[-4:]}: no se envió nada.",
            )
        continuar = self._esperar(
            lambda p: p.continuar_cuenta,
            10,
            "CUENTA_NO_ESCRITA",
            f"El BCP no dejó continuar con la cuenta que termina en {cuenta[-4:]}: no se envió "
            "nada.",
        )
        self._tocar(continuar)
        # Al cerrarse el teclado, «Continuar» baja: si el toque cayó antes, se repite una vez en
        # su nueva posición. Solo avanza de pantalla: no mueve dinero.
        repetir = [self._reloj() + 4]

        def llego(p: PantallaBcp) -> PantallaBcp | None:
            if p.campo_monto is not None:
                return p
            otra_vez = p.continuar_cuenta
            if repetir and self._reloj() >= repetir[0] and otra_vez and not p.cargando:
                repetir.clear()
                self._tocar(otra_vez)
                return None
            if p.campo_cuenta is not None and (error := p.alguno(TEXTOS_CUENTA_ERRADA)):
                raise self._fallar_sin_envio(
                    "CUENTA_DESTINO_INVALIDA",
                    f"El BCP no acepta la cuenta del proveedor que termina en {cuenta[-4:]} "
                    f"(«{error}»). Revisa la cuenta registrada del proveedor: no se envió nada.",
                )
            return None

        pantalla = self._esperar(
            llego,
            25,
            "CUENTA_DESTINO_INVALIDA",
            f"El BCP no aceptó la cuenta que termina en {cuenta[-4:]}: no se envió nada.",
        )
        titular = pantalla.titular
        if not titular:
            raise self._fallar_sin_envio(
                "TITULAR_NO_VISIBLE",
                "El BCP no mostró a nombre de quién está la cuenta: no se envió nada.",
            )
        if not titular_coincide(titular, titulares):
            raise self._fallar_sin_envio(
                "TITULAR_NO_COINCIDE",
                f"La cuenta que termina en {cuenta[-4:]} está a nombre de «{titular}», no del "
                "proveedor. Revisa la cuenta registrada del proveedor: no se envió nada.",
            )
        visibles = pantalla.cuentas_visibles()
        if visibles and cuenta not in visibles:
            raise self._fallar_sin_envio(
                "CUENTA_NO_COINCIDE",
                f"El BCP muestra otra cuenta, no la que termina en {cuenta[-4:]}: no se envió "
                "nada.",
            )
        return titular

    def _verificar_origen(self, origen: str, importe: Decimal) -> None:
        """La tarjeta «Desde» es la cuenta del BCP que registró el gerente y tiene saldo."""
        pantalla = self._pantalla()
        ultimos = pantalla.origen
        if not ultimos:
            raise self._fallar_sin_envio(
                "ORIGEN_NO_VISIBLE",
                "El BCP no mostró desde qué cuenta sale el dinero: no se envió nada.",
            )
        if not origen.endswith(ultimos):
            raise self._fallar_sin_envio(
                "ORIGEN_NO_COINCIDE",
                f"El BCP propone pagar desde la cuenta que termina en {ultimos}, no desde la "
                f"registrada del gerente, que termina en {origen[-4:]}: no se envió nada.",
            )
        saldo = pantalla.saldo_origen
        if saldo is not None and saldo < importe:
            raise self._fallar_sin_envio(
                "SALDO_INSUFICIENTE",
                f"La cuenta del BCP del gerente tiene S/ {saldo} y la cuota es S/ {importe}: no "
                "se envió nada.",
            )

    def _escribir_monto(self, importe: Decimal) -> None:
        """El monto se escribe en céntimos, como en un cajero, y se comprueba lo que quedó."""
        pantalla = self._pantalla()
        campo = pantalla.campo_monto
        if campo is None:
            raise self._fallar_sin_envio(
                "BCP_SIN_MONTO", "El BCP no mostró el campo del monto: no se envió nada."
            )
        self._tocar(campo)
        self._pausa(0.5)
        self._escribir(importe_en_centimos(importe))
        self._pausa(0.8)
        self._ocultar_teclado()
        pantalla = self._pantalla()
        if aviso := pantalla.alguno(TEXTOS_SALDO):
            raise self._fallar_sin_envio(
                "SALDO_INSUFICIENTE",
                f"La cuenta del BCP del gerente no tiene saldo para este pago («{aviso}»): no se "
                "envió nada.",
            )
        if aviso := pantalla.alguno(TEXTOS_LIMITE):
            raise self._fallar_sin_envio(
                "LIMITE_EXCEDIDO",
                f"El BCP no deja transferir este monto («{aviso}»): no se envió nada.",
            )
        escrito = leer_importe(pantalla.campo_monto.texto if pantalla.campo_monto else None)
        if escrito != importe:
            raise self._fallar_sin_envio(
                "IMPORTE_NO_COINCIDE",
                f"El BCP muestra S/ {escrito or 0} y la cuota es S/ {importe}: no se envió nada.",
            )

    def _realizar(self) -> None:
        """«Realizar transferencia» envía el dinero. Si el BCP pide el Token Digital, este se
        valida solo en la misma app: basta avanzar con «Siguiente» hasta la constancia."""
        pantalla = self._pantalla()
        boton = pantalla.boton_transferir
        if boton is None or not boton.habilitado:
            raise self._fallar_sin_envio(
                "BCP_NO_DEJA_TRANSFERIR",
                "El BCP no dejó tocar «Realizar transferencia»: no se envió nada.",
            )
        if self._simulacro:
            raise self._fallar_sin_envio(
                "SIMULACRO", "Simulacro: todo listo para transferir, no se envió nada."
            )
        self._enviando = True
        self._tocar(boton)
        pasos_token = 0
        tocado: list[float] = []

        def resultado(p: PantallaBcp) -> str | None:
            nonlocal pasos_token
            if p.exito:
                return "exito"
            if p.alguno(TEXTOS_SALDO):
                return "saldo"
            if p.pide_token:
                siguiente = p.avanzar_token
                # Un toque por pantalla: se espera a que el BCP responda antes del siguiente.
                if (
                    siguiente
                    and pasos_token < MAXIMO_PASOS_TOKEN
                    and (not tocado or self._reloj() - tocado[-1] >= 3)
                ):
                    pasos_token += 1
                    tocado.append(self._reloj())
                    logger.info("BCP: Token, se tocó «%s»", _etiqueta(siguiente))
                    self._tocar(siguiente)
                return None
            if p.campo_monto is None and p.alguno(TEXTOS_ERROR):
                return "error"
            return None

        try:
            final = self._esperar(resultado, 60, "ENVIO_EN_DUDA", "")
        except FalloCelular as error:
            if pasos_token == 0 and self._pantalla().pide_token:
                # El Token no avanzó: la operación quedó sin confirmar.
                raise self._fallar_sin_envio(
                    "TOKEN_SIN_AVANZAR",
                    "El BCP pidió el Token y no apareció «Siguiente» para confirmarlo: no se "
                    "envió nada. Revisa el BCP en el celular.",
                ) from error
            raise FalloCelular(
                "ENVIO_EN_DUDA",
                "Tocamos «Realizar transferencia», pero el BCP no mostró «Transferencia "
                "exitosa». Revisa los movimientos de la cuenta en el BCP: puede que el dinero sí "
                "haya salido.",
                en_duda=True,
            ) from error
        if final == "exito":
            return
        if final == "saldo" and pasos_token == 0:
            raise self._fallar_sin_envio(
                "SALDO_INSUFICIENTE",
                "El BCP rechazó la transferencia por saldo insuficiente: no se envió nada.",
            )
        mensaje = self._pantalla().alguno(TEXTOS_ERROR + TEXTOS_SALDO) or "un error"
        self._shell("am", "force-stop", PAQUETE_BCP)
        raise FalloCelular(
            "ENVIO_EN_DUDA",
            f"El BCP respondió «{mensaje}» al transferir. Revisa los movimientos de la cuenta en "
            "el BCP antes de volver a pagar esta cuota.",
            en_duda=True,
        )

    # La constancia

    def _constancia(self, titular: str, importe: Decimal) -> Constancia:
        """La que descarga el BCP; si no se puede, una captura de la pantalla de éxito."""
        self._pausa(1.0)
        pantalla = self._pantalla()
        operacion = pantalla.operacion
        enviado = pantalla.importe_enviado
        imagen, formato = self._descargar(pantalla)
        if imagen is None:
            try:
                imagen, formato = self._adb("exec-out", "screencap", "-p"), "png"
            except FalloCelular as error:
                raise FalloCelular(
                    error.codigo,
                    "La transferencia se hizo, pero no pudimos traer la constancia. Descárgala en "
                    "el BCP y súbela como voucher.",
                ) from error
        self._shell("am", "force-stop", PAQUETE_BCP)
        return Constancia(
            imagen=imagen,
            destinatario=titular,
            importe=enviado if enviado is not None else importe,
            formato=formato,
            operacion=operacion,
        )

    def _descargar(self, pantalla: PantallaBcp) -> tuple[bytes | None, str]:
        """«Descargar» → «Guardar» en Descargas; se trae el archivo y se borra del celular."""
        boton = pantalla.id("fltDownloadButton")
        if boton is None:
            return None, ""
        self._tocar(boton)
        try:
            dialogo = self._esperar(
                lambda p: p if p.recurso(GUARDAR_ARCHIVO) else None,
                15,
                "SIN_DIALOGO",
                "",
            )
        except FalloCelular:
            logger.warning("BCP: no apareció el diálogo para guardar la constancia")
            return None, ""
        nombre = next((n.texto.strip() for n in dialogo.recurso(NOMBRE_ARCHIVO)), "")
        self._tocar(dialogo.recurso(GUARDAR_ARCHIVO)[0])
        try:
            self._esperar(lambda p: p.contiene("Constancia guardada") or None, 8, "", "")
        except FalloCelular:
            pass
        if not ARCHIVO_CONSTANCIA.fullmatch(nombre):
            nombre = self._shell("ls", "-t", DESCARGAS).decode().split("\n", 1)[0].strip()
            if not ARCHIVO_CONSTANCIA.fullmatch(nombre):
                return None, ""
        ruta = f"{DESCARGAS}/{nombre}"
        try:
            datos = self._adb("exec-out", "cat", ruta)
        finally:
            self._shell("rm", "-f", ruta)
        formato = nombre.rsplit(".", 1)[-1].lower().replace("jpeg", "jpg")
        valido = (
            datos.startswith(b"\xff\xd8")
            if formato == "jpg"
            else datos.startswith(b"\x89PNG" if formato == "png" else b"%PDF")
        )
        return (datos, formato) if valido else (None, "")


def main() -> None:
    """Simulacro contra el celular conectado, sin enviar dinero: recorre todo y se detiene antes de
    «Realizar transferencia». Con --volcado guarda cada pantalla distinta en esa carpeta (la clave
    se tapa), para estudiar los árboles reales.

    uv run python -m app.yape.infraestructura.bcp 57003860591040 1.00 "Titular" --origen <cuenta>
    """
    import argparse
    import getpass
    import pathlib
    import sys

    from app.core.config import settings
    from app.yape.infraestructura.guia import guia_de

    argumentos = argparse.ArgumentParser(description=main.__doc__)
    argumentos.add_argument("cuenta")
    argumentos.add_argument("importe", type=Decimal)
    argumentos.add_argument("titulares", nargs="+")
    argumentos.add_argument("--origen", required=True, help="la cuenta del BCP del gerente")
    argumentos.add_argument("--volcado", type=pathlib.Path)
    leidos = argumentos.parse_args()
    clave = getpass.getpass("Clave de internet del BCP (no se muestra): ")
    pin = getpass.getpass("PIN del celular (no se muestra): ")
    celular = CelularBcp(
        guia=guia_de(settings), adb=settings.yape_adb, serial=settings.yape_serial, simulacro=True
    )
    if leidos.volcado:
        carpeta: pathlib.Path = leidos.volcado
        carpeta.mkdir(parents=True, exist_ok=True)
        anterior = [""]

        def volcar(xml: str) -> None:
            if xml == anterior[0]:
                return
            anterior[0] = xml
            tapado = xml.replace(clave, "******") if clave else xml
            numero = len(list(carpeta.glob("*.xml"))) + 1
            (carpeta / f"{numero:03d}.xml").write_text(tapado)

        celular.volcado = volcar

    def avance(paso: Paso) -> None:
        sys.stdout.write(f"- {paso}\n")

    try:
        celular.transferir(
            solo_digitos(leidos.cuenta),
            leidos.importe,
            tuple(leidos.titulares),
            solo_digitos(leidos.origen),
            clave,
            pin,
            avance,
        )
    except FalloCelular as error:
        sys.stdout.write(f"{error.codigo}: {error.mensaje}\n")
        sys.exit(0 if error.codigo == "SIMULACRO" else 1)


if __name__ == "__main__":
    main()
