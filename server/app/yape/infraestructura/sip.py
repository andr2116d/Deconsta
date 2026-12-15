"""A nombre de quién está la billetera de un celular, leído en Sip (app Tarjeta Oh) por ADB.

Sip permite enviar a cualquier billetera (Yape, Plin, BCP…) y, antes de pedir el monto, muestra
el nombre completo del titular del número y las billeteras a las que se le puede enviar. Con eso
se comprueba, sin mover dinero, que la billetera que registra el gerente es suya.

El celular se prepara como para cualquier método (`android.py`). Se abre Tarjeta Oh, se toca
«Ingresar con clave Sip» y se escribe la clave tocando cada dígito del teclado, que cambia de
orden cada vez. En el inicio, «Sipear» (la barra de abajo) → «Buscar amigos o celular» → el
número. El resultado es el contacto guardado o «Nuevo Número»; al tocarlo aparece el titular y
«Elige dónde enviar», o «Número sin cuenta» si no tiene ninguna billetera. Se leen las opciones
de destino y se cierra la app: nunca se escribe un monto ni se toca «Siguiente».

Sip es una app de Flutter: casi nada tiene id ni texto, todo se reconoce por su descripción.
"""

import logging
import re
import time
from collections.abc import Callable

from app.yape.dominio.errores import FalloCelular
from app.yape.dominio.modelos import TitularBilletera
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

PAQUETE_SIP = "pe.solera.tarjetaoh"
SIN_CUENTA = "Número sin cuenta"
ELIGE_DESTINO = "Elige dónde enviar"
# Lo que el flujo nunca toca: mueve dinero o invita al número a registrarse.
PROHIBIDO = re.compile(r"siguiente|invitar|pagar|confirmar", re.IGNORECASE)


def _etiqueta(nodo: Nodo) -> str:
    return " ".join((nodo.texto or nodo.descripcion).split())


class PantallaSip(Pantalla):
    def etiquetada(self, valor: str) -> Nodo | None:
        return next((n for n in self.nodos if _etiqueta(n) == valor), None)

    @property
    def de_sip(self) -> bool:
        return self.de(PAQUETE_SIP)

    @property
    def ingresar(self) -> Nodo | None:
        return self.etiquetada("Ingresar con clave Sip")

    @property
    def teclado(self) -> dict[str, Nodo]:
        """El teclado de la clave: sus dígitos cambian de lugar en cada ingreso."""
        if not self.contiene("Ingresa tu clave"):
            return {}
        return {
            n.texto: n
            for n in self.nodos
            if n.clase == "Button" and len(n.texto) == 1 and n.texto.isdigit()
        }

    @property
    def clave_rechazada(self) -> bool:
        return any(
            t in _etiqueta(n).casefold()
            for n in self.nodos
            for t in ("clave incorrecta", "clave errada", "bloquead", "intentos")
        )

    @property
    def inicio(self) -> bool:
        return any(_etiqueta(n).startswith("Hola ") for n in self.nodos) and bool(self.sipear)

    @property
    def sipear(self) -> Nodo | None:
        """El «Sipear» de la barra de abajo: el atajo de arriba no responde al toque."""
        return self.etiquetada("Sipear Sipear")

    @property
    def buscador(self) -> Nodo | None:
        if self.etiquetada("Buscar amigos o celular") is None:
            return None
        return next((n for n in self.nodos if n.clase == "EditText"), None)

    def resultado(self, numero: str) -> Nodo | None:
        """El contacto guardado o «Nuevo Número» con ese celular («930 278 790»)."""
        visible = f"{numero[:3]} {numero[3:6]} {numero[6:]}"
        return next(
            (
                n
                for n in self.nodos
                if n.clicable and _etiqueta(n).endswith(visible) and n.clase != "EditText"
            ),
            None,
        )

    @property
    def sin_cuenta(self) -> bool:
        return self.etiquetada(SIN_CUENTA) is not None

    @property
    def por_ahora_no(self) -> Nodo | None:
        return self.etiquetada("Por ahora no")

    @property
    def titular(self) -> str | None:
        """El nombre completo que muestra Sip sobre «Elige dónde enviar». En el árbol van el
        avatar (una letra), el número enmascarado («••• ••• 729») y el nombre."""
        candidatos = []
        for nodo in self.nodos:
            etiqueta = _etiqueta(nodo)
            if etiqueta == ELIGE_DESTINO:
                break
            if (
                len(etiqueta) > 3
                and "•" not in etiqueta
                and not etiqueta.startswith(("Saldo", "Sipear", "Actualizar"))
                and not re.search(r"\d", etiqueta)
            ):
                candidatos.append(etiqueta)
        return candidatos[-1] if candidatos else None

    @property
    def destino_elegido(self) -> Nodo | None:
        """El selector «Destino · Yape», que abre la lista de billeteras."""
        return next(
            (n for n in self.nodos if n.clicable and " Destino " in f" {_etiqueta(n)} "), None
        )

    @property
    def opciones_destino(self) -> tuple[str, ...]:
        """Las billeteras de la lista que abre el selector: lo que se puede tocar después del
        último «Elige dónde enviar», sin el selector ni el sombreado de fondo."""
        indices = [i for i, n in enumerate(self.nodos) if _etiqueta(n) == ELIGE_DESTINO]
        if not indices:
            return ()
        return tuple(
            _etiqueta(n)
            for n in self.nodos[indices[-1] + 1 :]
            if n.clicable
            and _etiqueta(n)
            and _etiqueta(n) != "Sombreado"
            and " Destino " not in f" {_etiqueta(n)} "
            and not n.clase == "EditText"
        )


class CelularSip(Android[PantallaSip]):
    def __init__(
        self,
        *,
        clave: str | None,
        adb: str = "adb",
        serial: str | None = None,
        ejecutor: Ejecutor = ejecutar_adb,
        pausa: Callable[[float], None] = time.sleep,
        reloj: Callable[[], float] = time.monotonic,
        guia: GuiaPantalla | None = None,
    ) -> None:
        super().__init__(
            PantallaSip,
            adb=adb,
            serial=serial,
            ejecutor=ejecutor,
            pausa=pausa,
            reloj=reloj,
            guia=guia,
        )
        # La clave de Sip es una sola, la del celular de pagos: va en la configuración.
        self._clave = clave or ""

    def titular_de(self, numero: str, pin: str) -> TitularBilletera:
        """El titular del número y sus billeteras, según Sip. `pin` desbloquea el celular (sin
        él, se usa la clave de Sip). Al terminar, o si algo falla, Sip se cierra."""
        if not self._clave:
            raise FalloCelular(
                "SIP_SIN_CLAVE",
                "Falta la clave de Sip en la configuración (SIP_CLAVE): no se puede verificar.",
            )
        self._exigir_conectado()
        self._empezar()
        try:
            self._preparar(pin or self._clave, PAQUETE_SIP)
            self._abrir(
                PAQUETE_SIP,
                lambda p: p.de_sip,
                "SIP_NO_ABRIO",
                "Sip (Tarjeta Oh) no se abrió en el celular.",
            )
            self._ingresar()
            self._buscar(numero)
            return self._leer()
        finally:
            self._shell("am", "force-stop", PAQUETE_SIP)

    def _tocar_seguro(self, nodo: Nodo) -> None:
        if PROHIBIDO.search(_etiqueta(nodo)):
            raise FalloCelular("SIP_TOQUE_PROHIBIDO", f"Se evitó tocar «{_etiqueta(nodo)}».")
        self._tocar(nodo)

    def _ingresar(self) -> None:
        """«Ingresar con clave Sip» y la clave una sola vez, dígito por dígito."""
        escrita = False
        limite = self._reloj() + 45
        ayuda = self._reloj() + ESPERA_ANTES_DE_AYUDA
        while self._reloj() < limite:
            pantalla = self._pantalla()
            if escrita and pantalla.clave_rechazada:
                raise FalloCelular(
                    "SIP_CLAVE_RECHAZADA",
                    "Sip no aceptó su clave (SIP_CLAVE). No la volvimos a intentar.",
                )
            if self._cancelar_huella(pantalla):
                pass
            elif pantalla.inicio:
                return
            elif (teclas := pantalla.teclado) and not escrita:
                if len(teclas) != 10:
                    raise FalloCelular("SIP_TECLADO_ILEGIBLE", "No pudimos leer el teclado de Sip.")
                for digito in self._clave:
                    self._tocar(teclas[digito])
                    self._pausa(0.25)
                escrita = True
                limite = self._reloj() + 30
            elif (boton := pantalla.ingresar) is not None and not escrita:
                self._tocar(boton)
            elif pantalla.cargando:
                ayuda = self._reloj() + ESPERA_ANTES_DE_AYUDA
            elif self._reloj() >= ayuda:
                self._auxilio("Llegar al ingreso de Sip o a su pantalla de inicio", pantalla)
                ayuda = self._reloj() + ESPERA_ANTES_DE_AYUDA
            self._pausa(0.8)
        raise FalloCelular("SIP_NO_INGRESO", "Sip no llegó a su pantalla de inicio.")

    def _buscar(self, numero: str) -> None:
        sipear = self._esperar(
            lambda p: p.sipear,
            15,
            "SIP_SIN_SIPEAR",
            "Sip no muestra «Sipear».",
            objetivo="Llegar al inicio de Sip, con «Sipear» en la barra de abajo",
        )
        self._tocar(sipear)
        buscador = self._esperar(
            lambda p: p.buscador,
            20,
            "SIP_SIN_BUSCADOR",
            "Sip no mostró «Buscar amigos o celular».",
        )
        self._tocar(buscador)
        self._pausa(0.5)
        self._escribir(numero)
        self._pausa(1.0)
        self._ocultar_teclado()
        resultado = self._esperar(
            lambda p: p.resultado(numero),
            15,
            "SIP_SIN_RESULTADO",
            f"Sip no encontró el número que termina en {numero[-3:]}.",
        )
        self._tocar_seguro(resultado)

    def _leer(self) -> TitularBilletera:
        pantalla = self._esperar(
            lambda p: p if (p.sin_cuenta or p.destino_elegido) else None,
            20,
            "SIP_SIN_TITULAR",
            "Sip no mostró a nombre de quién está el número.",
        )
        if pantalla.sin_cuenta:
            return TitularBilletera(None)
        titular = pantalla.titular
        selector = pantalla.destino_elegido
        assert selector is not None
        self._tocar_seguro(selector)
        lista = self._esperar(
            lambda p: p if p.opciones_destino else None,
            10,
            "SIP_SIN_DESTINOS",
            "Sip no mostró a qué billeteras se puede enviar.",
        )
        return TitularBilletera(titular, lista.opciones_destino)


def main() -> None:
    """Lee el titular de un número en Sip, sin mover dinero:

    uv run python -m app.yape.infraestructura.sip 952298729
    """
    import argparse
    import getpass
    import sys

    from app.core.config import settings

    argumentos = argparse.ArgumentParser(description=main.__doc__)
    argumentos.add_argument("numero")
    leidos = argumentos.parse_args()
    clave = settings.sip_clave.get_secret_value() if settings.sip_clave else None
    clave = clave or getpass.getpass("Clave de Sip (no se muestra): ")
    pin = getpass.getpass("PIN del celular (vacío si está desbloqueado): ")
    celular = CelularSip(clave=clave, adb=settings.yape_adb, serial=settings.yape_serial)
    try:
        resultado = celular.titular_de(leidos.numero, pin)
    except FalloCelular as error:
        sys.stdout.write(f"{error.codigo}: {error.mensaje}\n")
        sys.exit(1)
    sys.stdout.write(f"Titular: {resultado.nombre}\nBilleteras: {', '.join(resultado.destinos)}\n")


if __name__ == "__main__":
    main()
