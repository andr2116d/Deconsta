"""El celular con Yape, manejado por ADB.

El celular se prepara como para cualquier método (`android.py`): encendido, desbloqueado con el PIN
(la misma clave de Yape) y sin apps abiertas. Luego se abre Yape, se cancela la huella y se entra
con la clave. Solo la constancia final se captura como imagen.

La clave nunca aparece en los comandos: el teclado de Yape cambia el orden de los números en cada
ingreso, así que se toca la posición de cada dígito. Se escribe una sola vez por yapeo: si Yape la
rechaza no se reintenta, para no bloquear la cuenta.
"""

import io
import logging
import re
import time
from collections.abc import Callable
from decimal import Decimal

from PIL import Image

from app.yape.dominio.errores import FalloCelular
from app.yape.dominio.modelos import (
    Constancia,
    Paso,
    es_el_numero,
    importe_para_yape,
    leer_importe,
    solo_digitos,
)
from app.yape.dominio.puertos import GuiaPantalla
from app.yape.infraestructura.android import (
    CONSULTAS_POR_OPERACION,
    ESPERA_ANTES_DE_AYUDA,
    Android,
    Ejecutor,
    Nodo,
    Pantalla,
    ejecutar_adb,
)

logger = logging.getLogger(__name__)

PAQUETE = "com.bcp.innovacxion.yapeapp"
CONSULTAS_POR_YAPEO = CONSULTAS_POR_OPERACION


class PantallaYape(Pantalla):
    """Las pantallas que reconoce el yapeo."""

    @property
    def de_yape(self) -> bool:
        return self.de(PAQUETE)

    @property
    def inicio(self) -> bool:
        return bool(self.descripcion("Yapear") and self.descripcion("Escanear QR"))

    @property
    def clave(self) -> bool:
        return self.texto("Ingresa tu clave") is not None

    @property
    def importe(self) -> bool:
        return self.descripcion("Soles a yapear") is not None

    @property
    def constancia(self) -> bool:
        return self.texto("¡Yapeaste!") is not None


# Si el celular no dice cuánto mide la barra de notificaciones: una proporción de la pantalla.
BARRA_ARRIBA = 0.045
# Veces que se escribe el número del proveedor si Yape no lo toma completo.
INTENTOS_NUMERO = 3


def _resultado_del_numero(pantalla: PantallaYape, numero: str) -> Nodo | None:
    """El resultado de la búsqueda que es ese celular: un contacto guardado o, si no lo es, el
    elemento que muestre el número."""
    contactos = pantalla.recurso("contentContactItem")
    for nodo in (*contactos, *pantalla.nodos):
        if nodo.recurso == "textfield-filtrar-contacto":
            continue
        if es_el_numero(nodo.descripcion, numero) or es_el_numero(nodo.texto, numero):
            return nodo
    return None


class CelularAdb(Android[PantallaYape]):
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
        clave_respaldo: str | None = None,
    ) -> None:
        super().__init__(
            PantallaYape,
            adb=adb,
            serial=serial,
            ejecutor=ejecutor,
            pausa=pausa,
            reloj=reloj,
            guia=guia,
        )
        self._clave = ""
        # Sin clave de Yape del gerente (modo prueba, solo con la tarjeta): la de la configuración.
        self._clave_respaldo = clave_respaldo
        # Recorre todo y se detiene justo antes de tocar «Yapear»: para probar sin enviar dinero.
        self._simulacro = simulacro

    def yapear(
        self, numero: str, importe: Decimal, clave: str, avance: Callable[[Paso], None]
    ) -> Constancia:
        avance(Paso.ABRIENDO)
        self._exigir_conectado()
        self._empezar()
        clave = clave or self._clave_respaldo or ""
        self._clave = clave
        try:
            self._preparar(clave, PAQUETE)
            self._abrir(
                PAQUETE,
                lambda p: p.de_yape,
                "YAPE_NO_ABRIO",
                "Yape no se abrió. Revisa la pantalla del celular y vuelve a intentarlo.",
            )
            avance(Paso.DESBLOQUEANDO)
            self._desbloquear()
        finally:
            self._clave = ""
        avance(Paso.BUSCANDO)
        destinatario = self._elegir(numero)
        avance(Paso.IMPORTE)
        self._escribir_importe(importe)
        avance(Paso.ENVIANDO)
        self._enviar()
        avance(Paso.CONSTANCIA)
        return self._constancia(destinatario)

    # Pasos de Yape

    def _desbloquear(self) -> None:
        """Siempre cancela la huella y entra con la clave."""
        clave_escrita = False
        en_la_clave = False
        limite = self._reloj() + 45
        ayuda = self._reloj() + ESPERA_ANTES_DE_AYUDA
        while self._reloj() < limite:
            pantalla = self._pantalla()
            en_la_clave = pantalla.clave
            if pantalla.inicio:
                return
            if self._cancelar_huella(pantalla):
                pass
            elif pantalla.clave and not clave_escrita:
                self._escribir_clave(pantalla)
                clave_escrita = True
                limite = self._reloj() + 20
            elif pantalla.clave and pantalla.contiene("incorrect"):
                break
            elif pantalla.cargando:
                ayuda = self._reloj() + ESPERA_ANTES_DE_AYUDA
            elif not pantalla.clave and self._reloj() >= ayuda:
                self._auxilio("Llegar a la pantalla de inicio de Yape", pantalla)
                ayuda = self._reloj() + ESPERA_ANTES_DE_AYUDA
            self._pausa(0.8)
        if clave_escrita and en_la_clave:
            raise FalloCelular(
                "CLAVE_RECHAZADA",
                "Yape no aceptó la clave que configuró el gerente. Que la revise; no la volvimos a "
                "intentar para no bloquear su cuenta.",
            )
        raise FalloCelular("YAPE_NO_INGRESO", "Yape no llegó a su pantalla de inicio.")

    def _escribir_clave(self, pantalla: PantallaYape) -> None:
        if not self._clave:
            raise FalloCelular(
                "SIN_CLAVE",
                "Yape pide la clave y el gerente no la configuró.",
            )
        teclas = {n.texto: n for n in pantalla.nodos if len(n.texto) == 1 and n.texto.isdigit()}
        if len(teclas) != 10:
            raise FalloCelular("TECLADO_ILEGIBLE", "No pudimos leer el teclado de la clave.")
        for digito in self._clave:
            self._tocar(teclas[digito])
            self._pausa(0.25)

    def _elegir(self, numero: str) -> str | None:
        pantalla = self._pantalla()
        self._tocar(pantalla.descripcion("Yapear"))  # type: ignore[arg-type]
        campo = self._esperar(
            lambda p: next(iter(p.recurso("textfield-filtrar-contacto")), None),
            15,
            "YAPE_SIN_BUSCADOR",
            "Yape no mostró el buscador de contactos.",
            objetivo="Llegar al buscador de contactos de Yapear",
        )
        self._tocar(campo)
        # El teclado tarda en abrirse: escrito muy pronto, Yape pierde dígitos.
        self._pausa(0.8)
        self._escribir_numero(numero)
        resultado = self._esperar(
            lambda p: _resultado_del_numero(p, numero),
            20,
            "NUMERO_NO_ENCONTRADO",
            f"Yape no encontró el número que termina en {numero[-3:]}.",
        )
        self._tocar(resultado)
        pantalla = self._esperar(
            lambda p: p if p.importe else None,
            20,
            "NUMERO_SIN_YAPE",
            f"Yape no dejó yapear al número que termina en {numero[-3:]}: revisa que tenga Yape.",
        )
        return _destinatario(pantalla)

    def _escribir_numero(self, numero: str) -> None:
        """Escribe el número y comprueba que el buscador lo tenga completo; si Yape perdió o
        agregó dígitos, lo borra y lo vuelve a escribir."""
        for _ in range(INTENTOS_NUMERO):
            self._shell("input", "text", numero)
            self._pausa(0.7)
            buscador = next(iter(self._pantalla().recurso("textfield-filtrar-contacto")), None)
            escrito = solo_digitos(buscador.texto if buscador else "")
            # Sin buscador visible (ya muestra el resultado) o con el número completo: listo.
            if buscador is None or escrito == numero:
                return
            self._shell("input", "keyevent", "KEYCODE_MOVE_END", *["KEYCODE_DEL"] * 15)
            self._pausa(0.5)
        raise FalloCelular(
            "NUMERO_NO_ESCRITO",
            f"Yape no tomó el número que termina en {numero[-3:]}: no se envió nada.",
        )

    def _campo_importe(self, pantalla: PantallaYape) -> Nodo | None:
        return next((n for n in pantalla.nodos if n.clase == "EditText"), None)

    def _escribir_importe(self, importe: Decimal) -> None:
        texto = importe_para_yape(importe)
        pantalla = self._pantalla()
        limite = next(
            (leer_importe(n.texto) for n in pantalla.nodos if "límite diario" in n.texto), None
        )
        if limite is not None and importe > limite:
            raise FalloCelular(
                "SUPERA_LIMITE_YAPE",
                f"La cuota pasa tu límite diario de Yape (S/ {limite}). Págala por otro medio.",
            )
        campo = self._campo_importe(pantalla)
        if campo is None:
            raise FalloCelular("YAPE_SIN_IMPORTE", "Yape no mostró el campo del importe.")
        self._tocar(campo)
        self._pausa(0.4)
        self._shell("input", "keyevent", "KEYCODE_MOVE_END", *["KEYCODE_DEL"] * 12)
        self._shell("input", "text", texto)
        self._pausa(0.8)
        pantalla = self._pantalla()
        campo = self._campo_importe(pantalla)
        boton = pantalla.descripcion("Yapear", clase="Button")
        if campo is None or leer_importe(campo.texto) != importe:
            raise FalloCelular(
                "IMPORTE_NO_ESCRITO", "Yape no tomó el importe de la cuota: no se envió nada."
            )
        if boton is None or not boton.habilitado:
            raise FalloCelular(
                "YAPE_NO_PERMITE", "Yape no habilitó el botón para yapear: no se envió nada."
            )

    def _enviar(self) -> None:
        pantalla = self._pantalla()
        boton = pantalla.descripcion("Yapear", clase="Button")
        if boton is None or not boton.habilitado:
            raise FalloCelular("YAPE_NO_PERMITE", "Yape no dejó yapear: no se envió nada.")
        if self._simulacro:
            # Cerrar Yape del todo: no queda ningún importe escrito esperando un toque.
            self._shell("am", "force-stop", PAQUETE)
            raise FalloCelular("SIMULACRO", "Simulacro: todo listo para yapear, no se envió nada.")
        self._enviando = True
        self._tocar(boton)
        # Desde aquí el dinero pudo salir: cualquier falla queda en duda.
        try:
            self._esperar(lambda p: p.constancia, 40, "SIN_CONSTANCIA", "")
        except FalloCelular as error:
            raise FalloCelular(
                error.codigo if error.codigo != "SIN_CONSTANCIA" else "ENVIO_EN_DUDA",
                "Tocamos «Yapear», pero Yape no mostró la constancia. Revisa tus movimientos en "
                "Yape: puede que el dinero sí haya salido.",
                en_duda=True,
            ) from error

    def _barras(self) -> tuple[int, int | None]:
        """Dónde terminan la barra de notificaciones (arriba) y empiezan los botones del sistema
        (abajo), según el celular. Si no lo dice, se usa una proporción de la pantalla."""
        try:
            salida = self._shell("dumpsys", "window")
        except FalloCelular:
            return 0, None
        texto = salida.decode(errors="ignore") if isinstance(salida, bytes) else str(salida)
        arriba = re.search(r"type=statusBars frame=\[0,0\]\[\d+,(\d+)\]", texto)
        abajo = re.search(r"type=navigationBars frame=\[0,(\d+)\]", texto)
        return (
            int(arriba.group(1)) if arriba else -1,
            int(abajo.group(1)) if abajo else None,
        )

    def _constancia(self, destinatario: str | None) -> Constancia:
        # La constancia aparece con una animación: se espera a que se asiente antes de capturarla.
        self._pausa(1.5)
        try:
            pantalla = self._pantalla()
            barras = self._barras()
            imagen = self._adb("exec-out", "screencap", "-p")
        except FalloCelular as error:
            raise FalloCelular(
                error.codigo,
                "El yapeo se hizo, pero no pudimos capturar la constancia. Toma una captura en el "
                "celular y súbela como voucher.",
                en_duda=False,
            ) from error
        corte = next((n.limites[1] for n in pantalla.nodos if n.texto == "Más en Yape"), None)
        importe = next(
            (leer_importe(n.descripcion) for n in pantalla.nodos if _es_importe(n)),
            None,
        )
        constancia = Constancia(
            imagen=_recortar(imagen, corte, barras),
            destinatario=_destinatario_constancia(pantalla) or destinatario,
            importe=importe,
        )
        self._shell("input", "keyevent", "KEYCODE_BACK")
        return constancia


def _destinatario(pantalla: PantallaYape) -> str | None:
    """El nombre que Yape muestra sobre el importe («Nicolas Rom*»)."""
    importe = pantalla.descripcion("Soles a yapear")
    tope = importe.limites[1] if importe else 0
    nombres = [
        n.texto
        for n in pantalla.nodos
        if n.clase == "TextView" and n.texto and n.texto != "Yapear a" and n.limites[3] <= tope
    ]
    return nombres[-1] if nombres else None


def _es_importe(nodo: Nodo) -> bool:
    """En la constancia, el importe se anuncia como «12.50 soles»."""
    return nodo.descripcion.endswith(" soles")


def _destinatario_constancia(pantalla: PantallaYape) -> str | None:
    """En la constancia, el nombre va justo después del importe."""
    nodos = pantalla.nodos
    for i, nodo in enumerate(nodos):
        if _es_importe(nodo) and i + 1 < len(nodos):
            return nodos[i + 1].texto or None
    return None


def _recortar(png: bytes, hasta: int | None, barras: tuple[int, int | None] = (0, None)) -> bytes:
    """Solo la constancia: sin la barra de notificaciones de arriba, sin los botones del sistema
    de abajo y sin la publicidad que Yape pone debajo. Si el celular no dijo dónde están las
    barras (-1 arriba), se usa una proporción de la pantalla."""
    try:
        with Image.open(io.BytesIO(png)) as imagen:
            arriba, abajo = barras
            if arriba < 0:
                arriba = round(imagen.height * BARRA_ARRIBA)
            fondo = imagen.height if abajo is None else min(abajo, imagen.height)
            if hasta:
                fondo = min(fondo, max(hasta - 24, imagen.height // 3))
            if arriba <= 0 and fondo >= imagen.height:
                return png
            salida = io.BytesIO()
            imagen.crop((0, max(0, arriba), imagen.width, fondo)).save(salida, format="PNG")
            return salida.getvalue()
    except OSError:
        logger.warning("No se pudo recortar la constancia de Yape; se usa entera.")
        return png


def main() -> None:
    """Simulacro contra el celular conectado, sin enviar dinero:

    uv run python -m app.yape.infraestructura.adb 974772906 1.00
    """
    import argparse
    import getpass
    import sys

    from app.core.config import settings

    argumentos = argparse.ArgumentParser(description=main.__doc__)
    argumentos.add_argument("numero")
    argumentos.add_argument("importe", type=Decimal)
    leidos = argumentos.parse_args()
    clave = getpass.getpass("Clave de Yape (no se muestra): ")
    from app.yape.infraestructura.guia import guia_de

    celular = CelularAdb(
        guia=guia_de(settings),
        adb=settings.yape_adb,
        serial=settings.yape_serial,
        simulacro=True,
    )

    def avance(paso: Paso) -> None:
        sys.stdout.write(f"- {paso}\n")

    try:
        celular.yapear(leidos.numero, leidos.importe, clave, avance)
    except FalloCelular as error:
        sys.stdout.write(f"{error.codigo}: {error.mensaje}\n")
        sys.exit(0 if error.codigo == "SIMULACRO" else 1)


if __name__ == "__main__":
    main()
