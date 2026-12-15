"""Un celular Android manejado por ADB, para cualquier método de pago (Yape, Plin…).

Antes de abrir cualquier app se prepara el celular: si la pantalla está apagada se enciende, si
está bloqueada se desliza y se escribe el PIN (una sola vez) y se cierran todas las apps desde
Recientes, para empezar siempre desde el mismo lugar. Al abrir la app, la huella que pide el
sistema se cancela.

Las apps de pago no dejan capturar sus pantallas con saldo, pero sí publican su árbol de
accesibilidad: cada paso lee la pantalla con `uiautomator dump` y toca los elementos por su texto,
su descripción o su id, sin coordenadas fijas. Si un paso no aparece, el guía (Claude) ayuda a
quitar lo que estorbe, lo menos posible.
"""

import logging
import re
import subprocess
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Self

from app.yape.dominio.errores import FalloCelular
from app.yape.dominio.puertos import Elemento, GuiaPantalla

logger = logging.getLogger(__name__)

ARCHIVO_PANTALLA = "/sdcard/deconsta-pantalla.xml"
SISTEMA = "com.android.systemui:id/"
LANZADOR = "com.sec.android.app.launcher:id/"
# La ventana del sistema que pide la huella o la cara al abrir una app de pago (Samsung).
BIOMETRIA = "com.samsung.android.biometrics.app.setting"
# Lo que el guía nunca puede tocar: lo que mueve dinero o acepta algo en nombre del gerente.
PELIGROSO = re.compile(
    r"yape[ao]r?\b|yapea|plinea|enviar|pag[ao]r?|confirm|acept|transfer|compr|recarg|aprob|"
    r"autoriz|continuar|siguiente",
    re.IGNORECASE,
)
# Cuánto se espera un paso antes de pedir ayuda al guía, y cuántas veces por operación.
ESPERA_ANTES_DE_AYUDA = 8.0
CONSULTAS_POR_OPERACION = 3

Ejecutor = Callable[[Sequence[str], float], bytes]


@dataclass(frozen=True)
class Nodo:
    texto: str
    descripcion: str
    recurso: str
    clase: str
    paquete: str
    habilitado: bool
    limites: tuple[int, int, int, int]
    clicable: bool = False

    @property
    def centro(self) -> tuple[int, int]:
        x1, y1, x2, y2 = self.limites
        return (x1 + x2) // 2, (y1 + y2) // 2


class Pantalla:
    def __init__(self, nodos: list[Nodo]) -> None:
        self.nodos = nodos

    @classmethod
    def desde_xml(cls, xml: str) -> Self:
        inicio = xml.find("<?xml")
        if inicio < 0:
            inicio = xml.find("<hierarchy")
        fin = xml.rfind("</hierarchy>")
        if inicio < 0 or fin < 0:
            raise ValueError("no es un volcado de uiautomator")
        raiz = ET.fromstring(xml[inicio : fin + len("</hierarchy>")])
        nodos = []
        for elemento in raiz.iter("node"):
            numeros = [
                int(n)
                for n in elemento.get("bounds", "[0,0][0,0]")
                .replace("][", ",")
                .strip("[]")
                .split(",")
            ]
            nodos.append(
                Nodo(
                    texto=elemento.get("text", ""),
                    descripcion=elemento.get("content-desc", ""),
                    recurso=elemento.get("resource-id", ""),
                    clase=elemento.get("class", "").rsplit(".", 1)[-1],
                    paquete=elemento.get("package", ""),
                    habilitado=elemento.get("enabled") == "true",
                    limites=(numeros[0], numeros[1], numeros[2], numeros[3]),
                    clicable=elemento.get("clickable") == "true",
                )
            )
        return cls(nodos)

    def texto(self, valor: str) -> Nodo | None:
        return next((n for n in self.nodos if n.texto == valor), None)

    def descripcion(self, valor: str, clase: str | None = None) -> Nodo | None:
        return next(
            (
                n
                for n in self.nodos
                if n.descripcion == valor and (clase is None or n.clase == clase)
            ),
            None,
        )

    def recurso(self, valor: str) -> list[Nodo]:
        return [n for n in self.nodos if n.recurso == valor]

    def contiene(self, valor: str) -> bool:
        valor = valor.casefold()
        return any(valor in n.texto.casefold() for n in self.nodos)

    def de(self, paquete: str) -> bool:
        """Si la pantalla es de esa app."""
        return any(n.paquete == paquete for n in self.nodos)

    @property
    def cancelar_biometria(self) -> Nodo | None:
        """El botón para cancelar la huella que pide el sistema al abrir una app de pago. Cada app
        la pide con su texto («Confirma tu dato biométrico», «¿Quieres iniciar sesión en BBVA con
        tu biometría?»), pero la ventana y su botón son del sistema."""
        return next(iter(self.recurso(f"{BIOMETRIA}:id/button_negative")), None) or (
            self.texto("CANCELAR") if self.contiene("dato biométrico") else None
        )

    @property
    def huella(self) -> bool:
        return self.cancelar_biometria is not None

    @property
    def cargando(self) -> bool:
        """La app está trabajando («Validando datos», «Cargando»): se espera, sin pedir ayuda."""
        return any(self.contiene(t) for t in ("validando", "cargando", "un momento", "procesando"))


def ejecutar_adb(comando: Sequence[str], espera: float) -> bytes:
    resultado = subprocess.run(list(comando), capture_output=True, timeout=espera, check=False)
    if resultado.returncode != 0:
        raise OSError(resultado.stderr.decode(errors="replace").strip() or "adb falló")
    return resultado.stdout


class Android[P: Pantalla]:
    """Lo común a cualquier app de pago. Cada método (Yape, Plin…) lo extiende con sus pasos."""

    def __init__(
        self,
        pantalla: type[P],
        *,
        adb: str = "adb",
        serial: str | None = None,
        ejecutor: Ejecutor = ejecutar_adb,
        pausa: Callable[[float], None] = time.sleep,
        reloj: Callable[[], float] = time.monotonic,
        guia: GuiaPantalla | None = None,
    ) -> None:
        self._fabrica = pantalla
        self._guia = guia
        self._consultas = 0
        # Tras tocar el botón que envía el dinero el guía ya no se consulta: nada se toca sin
        # saber qué es.
        self._enviando = False
        self._base = [adb, *(["-s", serial] if serial else [])]
        # Para los simulacros: recibe cada volcado de pantalla, para estudiar los árboles reales.
        self.volcado: Callable[[str], None] | None = None
        self._ejecutor = ejecutor
        self._pausa = pausa
        self._reloj = reloj

    # Comandos

    def _adb(self, *argumentos: str, espera: float = 20) -> bytes:
        try:
            return self._ejecutor([*self._base, *argumentos], espera)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise FalloCelular(
                "CELULAR_SIN_RESPUESTA",
                "El celular dejó de responder por ADB. Revisa el cable y que siga autorizado.",
            ) from error

    def _shell(self, *argumentos: str) -> bytes:
        return self._adb("shell", *argumentos)

    def _pantalla(self) -> P:
        # El volcado falla si la pantalla está animándose: se reintenta.
        for _ in range(4):
            crudo = self._adb(
                "exec-out",
                f"uiautomator dump {ARCHIVO_PANTALLA} >/dev/null 2>&1 && cat {ARCHIVO_PANTALLA}; "
                f"rm -f {ARCHIVO_PANTALLA}",
            )
            xml = crudo.decode("utf-8", errors="replace")
            if self.volcado:
                self.volcado(xml)
            try:
                return self._fabrica.desde_xml(xml)
            except (ValueError, ET.ParseError):
                self._pausa(0.4)
        raise FalloCelular("PANTALLA_ILEGIBLE", "No pudimos leer la pantalla del celular.")

    def _tocar(self, nodo: Nodo) -> None:
        x, y = nodo.centro
        self._shell("input", "tap", str(x), str(y))

    def _escribir(self, texto: str) -> None:
        """Escribe en el campo con el foco. `input text` pasa por la shell del celular: el texto va
        entre comillas simples y los espacios como %s, así ningún signo se interpreta."""
        seguro = texto.replace(" ", "%s").replace("'", "'\\''")
        self._shell("input", "text", f"'{seguro}'")

    def _teclado_abierto(self) -> bool:
        return b"mInputShown=true" in self._shell("dumpsys", "input_method")

    def _ocultar_teclado(self) -> None:
        """El teclado tapa los botones de abajo. Atrás solo lo cierra si está abierto: si no,
        sería volver de pantalla."""
        if self._teclado_abierto():
            self._shell("input", "keyevent", "KEYCODE_BACK")
            self._pausa(0.5)

    def _esperar[T](
        self,
        condicion: Callable[[P], T | None],
        segundos: float,
        codigo: str,
        mensaje: str,
        objetivo: str | None = None,
    ) -> T:
        """Hasta que la pantalla cumpla la condición. Con un objetivo, si tarda, pide ayuda al
        guía para quitar lo que estorbe."""
        inicio = self._reloj()
        limite = inicio + segundos
        ayuda = inicio + ESPERA_ANTES_DE_AYUDA
        while True:
            pantalla = self._pantalla()
            resultado = condicion(pantalla)
            if resultado is not None and resultado is not False:
                return resultado
            ahora = self._reloj()
            if ahora >= limite:
                raise FalloCelular(codigo, mensaje)
            if pantalla.cargando:
                ayuda = ahora + ESPERA_ANTES_DE_AYUDA
            elif objetivo and ahora >= ayuda:
                self._auxilio(objetivo, pantalla)
                ayuda = self._reloj() + ESPERA_ANTES_DE_AYUDA
            self._pausa(0.6)

    def _auxilio(self, objetivo: str, pantalla: Pantalla) -> None:
        """Lo último: el guía indica cómo salir de una pantalla desconocida. Se descarta todo toque
        a algo peligroso, a un campo de texto o a lo que no se puede tocar."""
        if self._guia is None or self._enviando or self._consultas >= CONSULTAS_POR_OPERACION:
            return
        self._consultas += 1
        visibles = [n for n in pantalla.nodos if n.texto or n.descripcion or n.recurso]
        elementos = [
            Elemento(
                i,
                re.sub(r"\d", "#", n.texto)[:80],
                re.sub(r"\d", "#", n.descripcion)[:80],
                n.recurso.rsplit("/", 1)[-1],
                n.clase,
            )
            for i, n in enumerate(visibles)
        ]
        indicacion = self._guia.indicar(objetivo, elementos)
        if indicacion is None:
            return
        logger.info("Guía: %s (%s)", indicacion.accion, indicacion.motivo)
        if indicacion.accion == "atras":
            self._shell("input", "keyevent", "KEYCODE_BACK")
        elif indicacion.accion == "tocar" and indicacion.indice is not None:
            if not 0 <= indicacion.indice < len(visibles):
                return
            nodo = visibles[indicacion.indice]
            if (
                nodo.clase == "EditText"
                or PELIGROSO.search(f"{nodo.texto} {nodo.descripcion}")
                or not (nodo.clicable or nodo.descripcion or nodo.texto)
            ):
                logger.warning("Guía: se descartó un toque no permitido")
                return
            self._tocar(nodo)

    # Lo que expone

    def conectado(self) -> bool:
        try:
            return self._adb("get-state", espera=5).strip() == b"device"
        except FalloCelular:
            return False

    def _exigir_conectado(self) -> None:
        if not self.conectado():
            raise FalloCelular(
                "CELULAR_NO_CONECTADO",
                "No hay un celular conectado por ADB. Conéctalo y acepta la depuración USB.",
            )

    def _empezar(self) -> None:
        """Cada operación empieza con el guía disponible y sin nada enviado."""
        self._consultas = 0
        self._enviando = False

    # Preparar el celular, para cualquier app

    def _encendido(self) -> bool:
        return b"mWakefulness=Awake" in self._shell("dumpsys", "power")

    def _bloqueado(self) -> bool:
        return b"isKeyguardShowing=true" in self._shell("dumpsys", "window")

    def _preparar(self, pin: str, paquete: str) -> None:
        """El celular encendido, desbloqueado y sin apps abiertas, para abrir la app desde cero."""
        if not self._encendido():
            self._shell("input", "keyevent", "KEYCODE_WAKEUP")
            self._pausa(0.6)
        if self._bloqueado():
            self._desbloquear_celular(pin)
        self._cerrar_todo(paquete)

    def _teclado_pin(self) -> P | None:
        """Desliza hacia arriba para que aparezca el teclado del PIN. La pantalla de bloqueo se
        apaga rápido: se enciende y se desliza en el mismo intento."""
        for _ in range(3):
            self._shell("input", "keyevent", "KEYCODE_WAKEUP")
            self._pausa(0.5)
            self._shell("input", "swipe", "540", "1800", "540", "500", "200")
            self._pausa(0.8)
            pantalla = self._pantalla()
            if pantalla.recurso(f"{SISTEMA}key1"):
                return pantalla
        return None

    def _desbloquear_celular(self, pin: str) -> None:
        """Con el PIN del celular, el mismo de las claves del gerente. Se escribe una sola vez."""
        if not pin:
            raise FalloCelular(
                "CELULAR_BLOQUEADO",
                "La pantalla del celular está bloqueada y no hay clave para desbloquearla.",
            )
        pantalla = self._teclado_pin()
        if pantalla is None:
            raise FalloCelular(
                "CELULAR_BLOQUEADO",
                "No apareció el teclado para desbloquear el celular. Desbloquéalo a mano.",
            )
        teclas = {d: pantalla.recurso(f"{SISTEMA}key{d}") for d in "0123456789"}
        aceptar = pantalla.recurso(f"{SISTEMA}key_enter_text") or pantalla.recurso(
            f"{SISTEMA}key_enter"
        )
        if not all(teclas.values()):
            raise FalloCelular("TECLADO_ILEGIBLE", "No pudimos leer el teclado del celular.")
        for digito in pin:
            self._tocar(teclas[digito][0])
            self._pausa(0.15)
        if aceptar:
            self._tocar(aceptar[0])
        else:
            self._shell("input", "keyevent", "KEYCODE_ENTER")
        limite = self._reloj() + 6
        while self._reloj() < limite:
            self._pausa(0.6)
            if not self._bloqueado():
                return
        raise FalloCelular(
            "PIN_CELULAR_RECHAZADO",
            "El celular no se desbloqueó con la clave. No la volvimos a intentar para no "
            "bloquearlo; desbloquéalo a mano.",
        )

    def _cerrar_todo(self, paquete: str) -> None:
        """Cierra todas las apps desde Recientes: la de pago u otra pudo quedar abierta a medias."""
        self._shell("input", "keyevent", "KEYCODE_APP_SWITCH")
        self._pausa(1.2)
        boton = next(iter(self._pantalla().recurso(f"{LANZADOR}clear_all")), None)
        if boton:
            self._tocar(boton)
            self._pausa(0.8)
        else:
            # Sin apps recientes no hay «Cerrar todo»: basta volver al inicio.
            self._shell("input", "keyevent", "KEYCODE_HOME")
        self._shell("am", "force-stop", paquete)

    def _abrir(self, paquete: str, listo: Callable[[P], bool], codigo: str, mensaje: str) -> None:
        """Abre la app desde cero. La huella que pide el sistema al abrirla tapa la app: también
        cuenta como abierta, y el paso siguiente la cancela."""
        self._shell("monkey", "-p", paquete, "-c", "android.intent.category.LAUNCHER", "1")
        self._esperar(lambda p: listo(p) or p.huella, 25, codigo, mensaje)

    def _cancelar_huella(self, pantalla: P) -> bool:
        """Toca CANCELAR si el sistema pide la huella. Devuelve si la canceló."""
        boton = pantalla.cancelar_biometria
        if boton is None:
            return False
        self._tocar(boton)
        return True
