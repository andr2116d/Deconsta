"""Leer el titular de un celular en Sip (Tarjeta Oh) contra un Sip simulado con los árboles reales
del 2026-12-15: todo se reconoce por la descripción, el teclado de la clave cambia de orden y el
selector «Elige dónde enviar» abre la lista de billeteras encima de la pantalla del monto."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from xml.sax.saxutils import quoteattr

import pytest

from app.yape.dominio.errores import FalloCelular
from app.yape.infraestructura.sip import CelularSip

SIP = "pe.solera.tarjetaoh"
CLAVE = "123456"
TECLADO = "0571936482"


@dataclass
class N:
    texto: str = ""
    descripcion: str = ""
    clase: str = "View"
    limites: tuple[int, int, int, int] = (0, 0, 0, 0)
    al_tocar: Callable[[], None] | None = None


@dataclass
class SipFalso:
    # numero -> (nombre del contacto o None, titular o None, billeteras)
    numeros: dict[str, tuple[str | None, str | None, tuple[str, ...]]] = field(
        default_factory=lambda: {
            "952298729": ("Dari", "Johel Andree Vargas Villanueva", ("Yape", "Bcp", "Plin")),
            "930278790": (None, None, ()),
        }
    )
    pantalla: str = "escritorio"
    clave: str = ""
    buscado: str = ""
    elegido: str = ""
    tocados: list[str] = field(default_factory=list)
    cerrado: bool = False

    def ir(self, pantalla: str) -> Callable[[], None]:
        def ir() -> None:
            self.pantalla = pantalla

        return ir

    def _digito(self, d: str) -> Callable[[], None]:
        def tocar() -> None:
            self.clave += d
            if len(self.clave) == 6:
                self.pantalla = "inicio" if self.clave == CLAVE else "clave_errada"

        return tocar

    def _elegir(self) -> None:
        self.elegido = self.buscado
        nombre, titular, _ = self.numeros[self.buscado]
        self.pantalla = "monto" if titular else "sin_cuenta"

    def nodos(self) -> list[N]:
        p = self.pantalla
        if p == "ingreso":
            return [
                N(descripcion="¡Hola de nuevo!"),
                N(descripcion="Pagar a\ncelular", clase="ImageView"),
                N(
                    descripcion="Ingresar con clave Sip",
                    limites=(45, 1770, 1035, 1880),
                    al_tocar=self.ir("teclado"),
                ),
            ]
        if p == "teclado":
            return [
                N(descripcion="Cerrar", clase="Button"),
                N("Ingresa tu clave", clase="TextView"),
                *[
                    N(
                        d,
                        clase="Button",
                        limites=(100 * i, 800, 100 * i + 90, 900),
                        al_tocar=self._digito(d),
                    )
                    for i, d in enumerate(TECLADO)
                ],
            ]
        if p == "clave_errada":
            return [N(descripcion="Clave incorrecta. Te quedan 2 intentos")]
        if p == "inicio":
            return [
                N(descripcion="Hola Johel Andreé"),
                N(descripcion="Sipear", limites=(93, 529, 194, 574)),
                N(descripcion="Transferir dinero"),
                N(
                    descripcion="Sipear\nSipear",
                    clase="ImageView",
                    limites=(551, 1958, 1046, 2138),
                    al_tocar=self.ir("buscar"),
                ),
            ]
        if p == "buscar":
            nodos = [
                N(descripcion="Sipear a celular"),
                N(descripcion="Saldo disponible: \nS/ 12.00"),
                N(descripcion="Buscar amigos o celular", limites=(48, 506, 807, 641)),
                N(self.buscado, clase="EditText", limites=(93, 540, 728, 607)),
                N(descripcion="Contactos"),
            ]
            if self.buscado in self.numeros:
                nombre = self.numeros[self.buscado][0] or "Nuevo Número"
                n = self.buscado
                nodos.append(
                    N(
                        descripcion=f"{nombre[0]}\n{nombre}\n{n[:3]} {n[3:6]} {n[6:]}",
                        limites=(45, 810, 1035, 993),
                        al_tocar=self._elegir,
                    )
                )
            return nodos
        if p == "sin_cuenta":
            return [
                N(descripcion="Número sin cuenta"),
                N(descripcion="No hay ninguna billetera asociada."),
                N(descripcion="Invitar", limites=(135, 1232, 945, 1389)),
                N(descripcion="Por ahora no", limites=(405, 1412, 675, 1524)),
            ]
        if p in ("monto", "destinos"):
            _, titular, destinos = self.numeros[self.elegido]
            nodos = [
                N(descripcion="Sipear a celular"),
                N(
                    descripcion="Saldo disponible: \nS/ 12.00\nSiguiente",
                    limites=(0, 281, 1080, 2205),
                    al_tocar=self._siguiente,
                ),
                N(descripcion="Actualizar"),
                N(descripcion=(titular or "X")[0]),
                N(descripcion=f"••• ••• {self.elegido[-3:]}"),
                N(descripcion=titular or ""),
                N(descripcion="Elige dónde enviar"),
                N(
                    descripcion=f"{destinos[0][0]}\nDestino\n{destinos[0]}",
                    limites=(45, 827, 1035, 1012),
                    al_tocar=self.ir("destinos"),
                ),
                N(descripcion="Monto a pagar"),
                N(clase="EditText", limites=(48, 1184, 987, 1336)),
            ]
            if p == "destinos":
                nodos += (
                    [N(descripcion="Elige dónde enviar")]
                    + [
                        N(
                            descripcion=d,
                            limites=(45, 1603 + 190 * i, 1035, 1766 + 190 * i),
                            al_tocar=lambda: None,
                        )
                        for i, d in enumerate(destinos)
                    ]
                    + [
                        N(
                            descripcion="Sombreado",
                            limites=(0, 0, 1080, 1434),
                            al_tocar=lambda: None,
                        )
                    ]
                )
            return nodos
        return []

    def _siguiente(self) -> None:
        raise AssertionError("nunca se toca «Siguiente»")

    def xml(self) -> str:
        nodos = "".join(
            f"<node text={quoteattr(n.texto)} content-desc={quoteattr(n.descripcion)}"
            f' resource-id="" class="android.widget.{n.clase}" package="{SIP}" enabled="true"'
            f' clickable="{str(n.al_tocar is not None).lower()}"'
            f' bounds="[{n.limites[0]},{n.limites[1]}][{n.limites[2]},{n.limites[3]}]" />'
            for n in self.nodos()
        )
        return f"<?xml version='1.0' ?><hierarchy>{nodos}</hierarchy>"

    def __call__(self, comando: Sequence[str], espera: float) -> bytes:
        a = list(comando[1:])
        if a == ["get-state"]:
            return b"device\n"
        if a[0] == "exec-out" and "uiautomator" in a[1]:
            return self.xml().encode()
        assert a[0] == "shell"
        if a[1:3] == ["input", "tap"]:
            x, y = int(a[3]), int(a[4])
            # Lo de encima (la lista de destinos) va al final del árbol: se toca primero.
            for n in reversed(self.nodos()):
                x1, y1, x2, y2 = n.limites
                if x1 <= x <= x2 and y1 <= y <= y2 and n.al_tocar:
                    self.tocados.append(n.texto or n.descripcion)
                    n.al_tocar()
                    break
        elif a[1:3] == ["input", "text"]:
            self.buscado = a[3].strip("'")
        elif a[1:3] == ["dumpsys", "power"]:
            return b"mWakefulness=Awake"
        elif a[1:3] == ["dumpsys", "window"]:
            return b"isKeyguardShowing=false"
        elif a[1:3] == ["dumpsys", "input_method"]:
            return b"mInputShown=false"
        elif a[1] == "monkey":
            self.pantalla = "ingreso"
            self.cerrado = False
        elif a[1:3] == ["am", "force-stop"]:
            self.cerrado = True
        return b""


class Tiempo:
    def __init__(self) -> None:
        self.ahora = 0.0

    def pausa(self, segundos: float) -> None:
        self.ahora += max(segundos, 0.5)

    def reloj(self) -> float:
        return self.ahora


def celular(sip: SipFalso, clave: str | None = CLAVE) -> CelularSip:
    tiempo = Tiempo()
    return CelularSip(clave=clave, ejecutor=sip, pausa=tiempo.pausa, reloj=tiempo.reloj)


def test_lee_el_titular_y_las_billeteras_de_un_contacto() -> None:
    sip = SipFalso()

    resultado = celular(sip).titular_de("952298729", "")

    assert resultado.nombre == "Johel Andree Vargas Villanueva"
    assert resultado.destinos == ("Yape", "Bcp", "Plin")
    # La clave, tocando cada dígito del teclado desordenado; y Sip queda cerrado.
    assert sip.clave == CLAVE
    assert sip.cerrado


def test_un_numero_sin_billetera_no_tiene_titular() -> None:
    sip = SipFalso()

    resultado = celular(sip).titular_de("930278790", "")

    assert resultado.nombre is None
    assert "Invitar" not in sip.tocados
    assert sip.cerrado


def test_un_numero_que_no_es_contacto_aparece_como_nuevo_numero() -> None:
    sip = SipFalso(numeros={"974772906": (None, "Nicolas Romero Castillo", ("Yape",))})

    resultado = celular(sip).titular_de("974772906", "")

    assert resultado.nombre == "Nicolas Romero Castillo"
    assert any(t.startswith("N\nNuevo Número") for t in sip.tocados)


def test_la_clave_rechazada_no_se_reintenta() -> None:
    sip = SipFalso()

    with pytest.raises(FalloCelular) as error:
        celular(sip, "654321").titular_de("952298729", "")

    assert error.value.codigo == "SIP_CLAVE_RECHAZADA"
    assert len(sip.clave) == 6
    assert sip.cerrado


def test_sin_clave_de_sip_no_abre_nada() -> None:
    sip = SipFalso()

    with pytest.raises(FalloCelular) as error:
        celular(sip, None).titular_de("952298729", "")

    assert error.value.codigo == "SIP_SIN_CLAVE"
    assert sip.pantalla == "escritorio"
