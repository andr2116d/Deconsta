"""El celular con Plin, dentro de la app de BBVA, manejado por ADB.

El celular se prepara como para cualquier método (`android.py`). Luego se abre BBVA, se cancela la
huella, se entra con la clave de acceso (una sola vez: a los 5 intentos fallidos BBVA la
bloquea) y se va a Plin → «Enviar a otro número»: el celular, la entidad de destino (la billetera
del proveedor: Plin, Yape…), el importe y la confirmación. La constancia se captura en dos partes,
porque no cabe en una pantalla.

Plin es una vista web: el árbol de accesibilidad conserva las pantallas anteriores debajo de la
actual. Por eso cada paso se reconoce por un texto que solo tiene ese paso (su ancla) y cada botón
se busca después de esa ancla, nunca por una posición suelta. El flujo siempre avanza hacia
adelante.
"""

import io
import logging
import time
from collections.abc import Callable
from decimal import Decimal

from PIL import Image

from app.yape.dominio.errores import FalloCelular
from app.yape.dominio.modelos import Constancia, Paso, es_el_numero, importe_para_yape, leer_importe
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

PAQUETE_BBVA = "com.bbva.nxt_peru"
ID = f"{PAQUETE_BBVA}:id/"

ANCLA_CONTACTO = "Elige o ingresa el número de tu contacto"
ANCLA_ENTIDAD = "Entidad de destino"
ANCLA_IMPORTE = "Ingresa el importe a enviar"
ANCLA_EXITO = "Operación exitosa"


def _etiqueta(nodo: Nodo) -> str:
    return (nodo.texto or nodo.descripcion).strip()


class PantallaBbva(Pantalla):
    """Las pantallas de BBVA y de Plin que reconoce el flujo."""

    @property
    def de_bbva(self) -> bool:
        return self.de(PAQUETE_BBVA)

    def despues_de(self, ancla: str) -> list[Nodo]:
        """Los nodos que siguen a la ancla en el árbol: los de su pantalla y quizá otras viejas."""
        for i, nodo in enumerate(self.nodos):
            if _etiqueta(nodo).startswith(ancla):
                return self.nodos[i + 1 :]
        return []

    def boton_despues_de(self, ancla: str, texto: str) -> Nodo | None:
        return next(
            (
                n
                for n in self.despues_de(ancla)
                if _etiqueta(n) == texto and n.clase == "Button" and n.habilitado
            ),
            None,
        )

    def campo_despues_de(self, ancla: str) -> Nodo | None:
        return next((n for n in self.despues_de(ancla) if n.clase == "EditText"), None)

    # Ingreso

    @property
    def ingreso(self) -> bool:
        return bool(self.recurso(f"{ID}editText") and self.recurso(f"{ID}loginWithPasswordButton"))

    @property
    def previa_al_ingreso(self) -> Nodo | None:
        """«Buenos días, … · Iniciar sesión»: la sesión se cerró con la app abierta."""
        if not self.contiene("Cambiar usuario"):
            return None
        return next(
            (n for n in self.nodos if _etiqueta(n) == "Iniciar sesión" and not n.recurso), None
        )

    @property
    def clave_incorrecta(self) -> bool:
        return self.contiene("Datos incorrectos")

    @property
    def inicio(self) -> bool:
        return any(n.recurso == "titleZone" and n.texto.startswith("Hola") for n in self.nodos)

    @property
    def ir_a_mis_productos(self) -> Nodo | None:
        """El botón de la bienvenida («¡Ya estás en tu app!»). Sigue en el árbol aunque ya no se
        vea, y el inicio se carga debajo antes de tocarlo: si se ve, lo dice la captura."""
        return next((n for n in self.nodos if n.texto == "Ir a mis productos"), None)

    # Plin

    @property
    def boton_plin(self) -> Nodo | None:
        return next(
            (n for n in self.nodos if n.texto == "Plin" and n.clase == "Button" and n.habilitado),
            None,
        )

    @property
    def enviar_a_otro_numero(self) -> Nodo | None:
        return next(
            (n for n in self.nodos if n.texto == "Enviar a otro número" and n.clase == "Button"),
            None,
        )

    @property
    def saldo_insuficiente(self) -> bool:
        return self.contiene("Saldo insuficiente")


class CelularBbva(Android[PantallaBbva]):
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
            PantallaBbva,
            adb=adb,
            serial=serial,
            ejecutor=ejecutor,
            pausa=pausa,
            reloj=reloj,
            guia=guia,
        )
        # Recorre todo y se detiene justo antes de tocar «Confirmar»: para probar sin enviar dinero.
        self._simulacro = simulacro

    def plinear(
        self,
        numero: str,
        importe: Decimal,
        entidad: str,
        clave: str,
        pin: str,
        avance: Callable[[Paso], None],
    ) -> Constancia:
        """Envía el importe al celular por Plin desde BBVA, a la billetera `entidad` del proveedor
        («Plin», «Yape»…). `clave` entra a BBVA; `pin` desbloquea el celular."""
        avance(Paso.ABRIENDO)
        self._exigir_conectado()
        self._empezar()
        self._preparar(pin, PAQUETE_BBVA)
        self._abrir(
            PAQUETE_BBVA,
            lambda p: p.de_bbva,
            "BBVA_NO_ABRIO",
            "BBVA no se abrió. Revisa la pantalla del celular y vuelve a intentarlo.",
        )
        avance(Paso.DESBLOQUEANDO)
        self._ingresar(clave)
        avance(Paso.BUSCANDO)
        self._ir_a_plin()
        destinatario = self._elegir(numero, entidad)
        avance(Paso.IMPORTE)
        self._escribir_importe(importe)
        destinatario = self._verificar(numero, entidad, importe) or destinatario
        avance(Paso.ENVIANDO)
        self._confirmar()
        avance(Paso.CONSTANCIA)
        return self._constancia(destinatario, importe)

    # Ingreso

    def _ingresar(self, clave: str) -> None:
        """Cancela la huella, entra con la clave una sola vez y llega al inicio de BBVA."""
        escrita = False
        limite = self._reloj() + 60
        ayuda = self._reloj() + ESPERA_ANTES_DE_AYUDA
        while self._reloj() < limite:
            pantalla = self._pantalla()
            if pantalla.clave_incorrecta:
                raise FalloCelular(
                    "CLAVE_RECHAZADA",
                    "BBVA no aceptó la clave de Plin que configuró el gerente. Que la revise; no "
                    "la volvimos a intentar porque BBVA la bloquea a los 5 intentos fallidos.",
                )
            if self._cancelar_huella(pantalla):
                pass
            elif (boton := pantalla.ir_a_mis_productos) is not None and self._se_ve_blanco(boton):
                self._tocar(boton)
                self._pausa(1.5)
            elif pantalla.inicio and escrita:
                return
            elif pantalla.ingreso and not escrita:
                if not clave:
                    raise FalloCelular(
                        "SIN_CLAVE", "BBVA pide la clave y el gerente no la configuró."
                    )
                self._tocar(pantalla.recurso(f"{ID}editText")[0])
                self._pausa(0.4)
                self._escribir(clave)
                self._pausa(0.6)
                entrar = self._pantalla().recurso(f"{ID}loginWithPasswordButton")
                if not entrar or not entrar[0].habilitado:
                    raise FalloCelular("BBVA_NO_INGRESO", "BBVA no tomó la clave de acceso.")
                self._tocar(entrar[0])
                escrita = True
                limite = self._reloj() + 40
            elif (previa := pantalla.previa_al_ingreso) is not None and not escrita:
                self._tocar(previa)
            elif pantalla.cargando:
                ayuda = self._reloj() + ESPERA_ANTES_DE_AYUDA
            elif self._reloj() >= ayuda and not escrita:
                self._auxilio("Llegar al ingreso de BBVA o a su pantalla de inicio", pantalla)
                ayuda = self._reloj() + ESPERA_ANTES_DE_AYUDA
            self._pausa(0.8)
        raise FalloCelular("BBVA_NO_INGRESO", "BBVA no llegó a su pantalla de inicio.")

    def _se_ve_blanco(self, nodo: Nodo) -> bool:
        """Si el fondo del botón, justo encima de su texto, se ve blanco en la captura."""
        try:
            with Image.open(io.BytesIO(self._adb("exec-out", "screencap", "-p"))) as imagen:
                x = (nodo.limites[0] + nodo.limites[2]) // 2
                y = max(nodo.limites[1] - 20, 0)
                if not (0 <= x < imagen.width and y < imagen.height):
                    return False
                color = imagen.convert("RGB").getpixel((x, y))
        except OSError:
            return False
        return isinstance(color, tuple) and all(c > 230 for c in color[:3])

    # Plin

    def _ir_a_plin(self) -> None:
        pantalla = self._pantalla()
        boton = pantalla.boton_plin
        if boton is None:
            raise FalloCelular("BBVA_SIN_PLIN", "BBVA no muestra el acceso a Plin.")
        self._tocar(boton)
        otro = self._esperar(
            lambda p: p.enviar_a_otro_numero,
            20,
            "BBVA_SIN_PLIN",
            "Plin no se abrió en BBVA.",
            objetivo="Llegar a la pantalla principal de Plin con «Enviar a otro número»",
        )
        self._tocar(otro)

    def _elegir(self, numero: str, entidad: str) -> str | None:
        """El celular y la entidad de destino. Devuelve el nombre, si BBVA ya lo muestra."""
        pantalla = self._esperar(
            lambda p: p if (p.saldo_insuficiente or p.campo_despues_de(ANCLA_CONTACTO)) else None,
            20,
            "PLIN_SIN_CONTACTO",
            "Plin no mostró el campo del número.",
        )
        if pantalla.saldo_insuficiente:
            raise FalloCelular(
                "SALDO_INSUFICIENTE",
                "La cuenta de BBVA del gerente no tiene saldo para este pago: no se envió nada.",
            )
        campo = pantalla.campo_despues_de(ANCLA_CONTACTO)
        assert campo is not None
        self._tocar(campo)
        self._pausa(0.5)
        self._escribir(numero)
        self._pausa(0.8)
        self._ocultar_teclado()
        continuar = self._esperar(
            lambda p: p.boton_despues_de(ANCLA_CONTACTO, "Continuar"),
            10,
            "PLIN_NO_TOMO_NUMERO",
            f"Plin no aceptó el número que termina en {numero[-3:]}: no se envió nada.",
        )
        self._tocar(continuar)
        opcion = self._esperar(
            lambda p: self._opcion_entidad(p, entidad),
            20,
            "SIN_ENTIDAD_DESTINO",
            f"El número que termina en {numero[-3:]} no tiene {entidad}: no se envió nada.",
        )
        self._tocar(opcion)
        return None

    @staticmethod
    def _opcion_entidad(pantalla: PantallaBbva, entidad: str) -> Nodo | None:
        """En «Entidad de destino», la opción de la billetera del proveedor (no la primera)."""
        if not pantalla.contiene(ANCLA_ENTIDAD):
            return None
        return next(
            (
                n
                for n in pantalla.despues_de(ANCLA_ENTIDAD)
                if _etiqueta(n).casefold() == entidad.casefold() and n.limites[1] > 300
            ),
            None,
        )

    def _escribir_importe(self, importe: Decimal) -> None:
        campo = self._esperar(
            lambda p: p.campo_despues_de(ANCLA_IMPORTE),
            20,
            "PLIN_SIN_IMPORTE",
            "Plin no mostró el campo del importe: no se envió nada.",
        )
        self._tocar(campo)
        self._pausa(0.5)
        self._escribir(importe_para_yape(importe))
        self._pausa(0.8)
        self._ocultar_teclado()
        continuar = self._esperar(
            lambda p: p.boton_despues_de(ANCLA_IMPORTE, "Continuar"),
            10,
            "IMPORTE_NO_ESCRITO",
            "Plin no tomó el importe de la cuota: no se envió nada.",
        )
        self._tocar(continuar)

    def _verificar(self, numero: str, entidad: str, importe: Decimal) -> str | None:
        """En la confirmación, antes de tocar «Confirmar»: el número, la entidad y el importe son
        los de la cuota y no hay comisión. Devuelve el nombre del destinatario."""
        pantalla = self._esperar(
            lambda p: p if p.boton_despues_de("Cuenta de origen", "Confirmar") else None,
            25,
            "PLIN_SIN_CONFIRMACION",
            "Plin no mostró la confirmación: no se envió nada.",
        )
        # Solo la confirmación: de «Cuenta de origen» a «Confirmar». Lo que sigue son pantallas
        # viejas (el número escrito en el paso del contacto también está ahí).
        nodos = pantalla.despues_de("Cuenta de origen")
        fin = next((i for i, n in enumerate(nodos) if _etiqueta(n) == "Confirmar"), len(nodos))
        nodos = nodos[:fin]
        textos = [_etiqueta(n) for n in nodos]
        if not any(es_el_numero(t, numero) for t in textos):
            raise FalloCelular(
                "NUMERO_NO_COINCIDE",
                f"La confirmación de Plin no muestra el número que termina en {numero[-3:]}: no "
                "se envió nada.",
            )
        i = next((i for i, t in enumerate(textos) if t.startswith(ANCLA_ENTIDAD)), None)
        destino = (
            (textos[i][len(ANCLA_ENTIDAD) :].strip() or textos[i + 1]) if i is not None else ""
        )
        if destino.casefold() != entidad.casefold():
            raise FalloCelular(
                "ENTIDAD_NO_COINCIDE",
                f"La confirmación de Plin envía a {destino or 'otra entidad'}, no a {entidad}: no "
                "se envió nada.",
            )
        importes = {leer_importe(t) for t in textos if "sol" in t.casefold() or "S/" in t}
        if importe not in importes:
            raise FalloCelular(
                "IMPORTE_NO_COINCIDE",
                "La confirmación de Plin no muestra el importe de la cuota: no se envió nada.",
            )
        if any(t.startswith("Comisión") and "gratis" not in t.casefold() for t in textos):
            comision = next(
                (leer_importe(t) for t in textos if t.startswith("Comisión")), Decimal("0")
            )
            if comision:
                raise FalloCelular(
                    "PLIN_CON_COMISION",
                    "Plin cobra una comisión por este envío: no se envió nada.",
                )
        # El nombre va justo antes del ícono de Plin.
        return next(
            (
                textos[j - 1]
                for j, n in enumerate(nodos)
                if n.descripcion == "plin-img" and j > 0 and textos[j - 1]
            ),
            None,
        )

    def _confirmar(self) -> None:
        pantalla = self._pantalla()
        boton = pantalla.boton_despues_de("Cuenta de origen", "Confirmar")
        if boton is None:
            raise FalloCelular("PLIN_SIN_CONFIRMACION", "Plin no dejó confirmar: no se envió nada.")
        if self._simulacro:
            self._shell("am", "force-stop", PAQUETE_BBVA)
            raise FalloCelular("SIMULACRO", "Simulacro: todo listo para plinear, no se envió nada.")
        self._enviando = True
        self._tocar(boton)
        try:
            self._esperar(lambda p: p.contiene(ANCLA_EXITO), 45, "ENVIO_EN_DUDA", "")
        except FalloCelular as error:
            raise FalloCelular(
                "ENVIO_EN_DUDA",
                "Tocamos «Confirmar», pero BBVA no mostró «Operación exitosa». Revisa tus "
                "movimientos en BBVA: puede que el dinero sí haya salido.",
                en_duda=True,
            ) from error

    def _constancia(self, destinatario: str | None, importe: Decimal) -> Constancia:
        """Dos capturas unidas: arriba el resultado; abajo, la entidad, el número de operación y
        el contacto. BBVA deja capturar esta pantalla."""
        self._pausa(1.5)
        try:
            pantalla = self._pantalla()
            arriba = self._adb("exec-out", "screencap", "-p")
            self._shell("input", "swipe", "540", "1700", "540", "900", "400")
            self._pausa(1.2)
            abajo = self._adb("exec-out", "screencap", "-p")
        except FalloCelular as error:
            raise FalloCelular(
                error.codigo,
                "El Plin se hizo, pero no pudimos capturar la constancia. Toma una captura en el "
                "celular y súbela como voucher.",
            ) from error
        textos = [_etiqueta(n) for n in pantalla.despues_de(ANCLA_EXITO)]
        nombre = next((textos[i + 1] for i, t in enumerate(textos[:-1]) if t == "Contacto"), None)
        enviado = next((leer_importe(t) for t in textos if t.endswith(("sol", "soles"))), None)
        self._shell("am", "force-stop", PAQUETE_BBVA)
        return Constancia(
            imagen=_unir(arriba, abajo),
            destinatario=nombre or destinatario,
            importe=enviado if enviado is not None else importe,
        )


def _unir(arriba: bytes, abajo: bytes) -> bytes:
    """Las dos capturas, una debajo de la otra, sin la barra de navegación del celular."""
    try:
        with Image.open(io.BytesIO(arriba)) as uno, Image.open(io.BytesIO(abajo)) as dos:
            alto = int(uno.height * 0.94)
            lienzo = Image.new("RGB", (uno.width, alto * 2), "black")
            lienzo.paste(uno.crop((0, 0, uno.width, alto)), (0, 0))
            lienzo.paste(dos.crop((0, 0, dos.width, alto)), (0, alto))
            salida = io.BytesIO()
            lienzo.save(salida, format="PNG")
            return salida.getvalue()
    except OSError:
        logger.warning("No se pudo unir la constancia de BBVA; se usa la primera captura.")
        return arriba


def main() -> None:
    """Simulacro contra el celular conectado, sin enviar dinero:

    uv run python -m app.yape.infraestructura.bbva 974772906 1.00 Yape
    """
    import argparse
    import getpass
    import sys

    from app.core.config import settings
    from app.yape.infraestructura.guia import guia_de

    argumentos = argparse.ArgumentParser(description=main.__doc__)
    argumentos.add_argument("numero")
    argumentos.add_argument("importe", type=Decimal)
    argumentos.add_argument("entidad", nargs="?", default="Plin")
    leidos = argumentos.parse_args()
    clave = getpass.getpass("Clave de BBVA (no se muestra): ")
    pin = getpass.getpass("PIN del celular (no se muestra): ")
    celular = CelularBbva(
        guia=guia_de(settings), adb=settings.yape_adb, serial=settings.yape_serial, simulacro=True
    )

    def avance(paso: Paso) -> None:
        sys.stdout.write(f"- {paso}\n")

    try:
        celular.plinear(leidos.numero, leidos.importe, leidos.entidad, clave, pin, avance)
    except FalloCelular as error:
        sys.stdout.write(f"{error.codigo}: {error.mensaje}\n")
        sys.exit(0 if error.codigo == "SIMULACRO" else 1)


if __name__ == "__main__":
    main()
