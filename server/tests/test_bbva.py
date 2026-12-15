"""Plin desde BBVA contra un BBVA simulado, sin ADB: reproduce lo aprendido en el celular. Las
pantallas viejas de la vista web quedan en el árbol y no responden; el inicio se carga debajo de la
bienvenida, que solo se distingue por la captura; «Plin» es a la vez el botón del inicio y una
entidad de destino."""

import io
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from xml.sax.saxutils import quoteattr

import pytest
from PIL import Image

from app.yape.dominio.errores import FalloCelular
from app.yape.dominio.modelos import Constancia, Paso
from app.yape.infraestructura.bbva import ANCLA_CONTACTO, ANCLA_IMPORTE, CelularBbva

CLAVE = "Clave-2026"
PIN = "211602"
NUMERO = "952298729"
BBVA = "com.bbva.nxt_peru"
BIOMETRIA = "com.samsung.android.biometrics.app.setting"


@dataclass
class N:
    texto: str = ""
    descripcion: str = ""
    recurso: str = ""
    clase: str = "TextView"
    habilitado: bool = True
    limites: tuple[int, int, int, int] = (0, 0, 0, 0)
    al_tocar: Callable[[], None] | None = None
    paquete: str = BBVA


@dataclass
class BbvaFalso:
    saldo: Decimal = Decimal("10")
    clave_correcta: bool = True
    entidades: tuple[str, ...] = ("Plin", "Bcp banco de crédito", "Sip", "Yape")
    # Lo que muestra la confirmación, por si BBVA cambiara algo.
    numero_en_confirmacion: str = "952 298 729"
    comision: str = "Comisión: Gratis"
    muestra_exito: bool = True
    pantalla: str = "escritorio"
    # Las pantallas por las que ya pasó la vista web: siguen en el árbol, debajo.
    viejas: list[str] = field(default_factory=list)
    inicio_cargado: bool = False
    clave: str = ""
    numero: str = ""
    importe: str = ""
    entidad: str = ""
    intentos_clave: int = 0
    enviado: bool = False
    tocados: list[str] = field(default_factory=list)

    def ir(self, pantalla: str) -> Callable[[], None]:
        def ir() -> None:
            if self.pantalla not in ("huella", "ingreso", "escritorio"):
                self.viejas.insert(0, self.pantalla)
            self.pantalla = pantalla

        return ir

    def nodos(self, pantalla: str) -> list[N]:
        if pantalla == "huella":
            return [
                N("¿Quieres iniciar sesión en BBVA con tu biometría?", paquete=BIOMETRIA),
                N(
                    "Cancelar",
                    recurso=f"{BIOMETRIA}:id/button_negative",
                    clase="Button",
                    limites=(390, 1769, 690, 1870),
                    al_tocar=self.ir("ingreso"),
                    paquete=BIOMETRIA,
                ),
            ]
        if pantalla == "ingreso":
            return [
                N(
                    self.clave,
                    "Clave de acceso",
                    f"{BBVA}:id/editText",
                    "EditText",
                    limites=(90, 569, 855, 621),
                ),
                N(
                    "Iniciar sesión",
                    recurso=f"{BBVA}:id/loginWithPasswordButton",
                    clase="Button",
                    habilitado=bool(self.clave),
                    limites=(45, 903, 1035, 1061),
                    al_tocar=self._entrar,
                ),
            ]
        if pantalla == "error_clave":
            return [N("Datos incorrectos"), N("Reintentar", clase="Button")]
        if pantalla == "bienvenida":
            return [
                N("¡Ya estás en tu app!"),
                N(
                    "Ir a mis productos",
                    limites=(90, 921, 990, 989),
                    al_tocar=self.ir("inicio"),
                ),
            ]
        if pantalla == "inicio":
            return [
                N("Hola, Johel Andree", recurso="titleZone", limites=(348, 168, 731, 230)),
                N(
                    "Plin",
                    clase="Button",
                    limites=(306, 913, 525, 1192),
                    al_tocar=self.ir("plin"),
                ),
            ]
        if pantalla == "plin":
            return [
                N("Preguntas frecuentes de plin", recurso="btn-faqs", clase="Button"),
                N(
                    "Enviar a otro número",
                    clase="Button",
                    limites=(396, 686, 686, 956),
                    al_tocar=self.ir("contacto" if self.saldo > 0 else "saldo0"),
                ),
            ]
        if pantalla == "saldo0":
            return [
                N("Envío a contactos", recurso="titleZone"),
                N("Saldo insuficiente para realizar esta operación."),
            ]
        if pantalla == "contacto":
            return [
                N("Envío a contactos", recurso="titleZone"),
                N("Contacto"),
                N(ANCLA_CONTACTO),
                N(self.numero, recurso="input", clase="EditText", limites=(47, 1020, 762, 1181)),
                N(
                    "Continuar",
                    clase="Button",
                    habilitado=bool(self.numero),
                    limites=(45, 1361, 1035, 1526),
                    al_tocar=self.ir("entidad"),
                ),
            ]
        if pantalla == "entidad":
            return [
                N("Entidad de destino", recurso="titleZone", limites=(353, 190, 727, 240)),
                N("", "Buscar", clase="EditText", limites=(45, 416, 1035, 573)),
                *[
                    N(
                        nombre,
                        limites=(270, 680 + 315 * i, 1035, 780 + 315 * i),
                        al_tocar=self._elegir(nombre),
                    )
                    for i, nombre in enumerate(self.entidades)
                ],
            ]
        if pantalla == "importe":
            return [
                N("Importe"),
                N(ANCLA_IMPORTE),
                N(self.importe, recurso="input", clase="EditText", limites=(47, 600, 1035, 750)),
                N(
                    "Continuar",
                    clase="Button",
                    habilitado=bool(self.importe),
                    limites=(45, 868, 1035, 1030),
                    al_tocar=self.ir("confirmacion"),
                ),
            ]
        if pantalla == "confirmacion":
            return [
                N("Envío a contactos", recurso="titleZone"),
                N("Cuenta de origen"),
                N("Contacto"),
                N("Johel a vargas v"),
                N("", "plin-img", clase="Image"),
                N(self.numero_en_confirmacion),
                N("Entidad de destino"),
                N(self.entidad),
                N("Importe a enviar"),
                N(f"{self.importe} soles"),
                N(self.comision),
                N(
                    "Confirmar",
                    clase="Button",
                    limites=(45, 2003, 1035, 2160),
                    al_tocar=self._confirmar,
                ),
            ]
        if pantalla == "exito":
            return [
                N("Envío a contactos", recurso="titleZone"),
                N("Operación exitosa"),
                N(f"{self.importe} soles"),
                N("Entidad de destinoYape"),
                N("Número de operación0FFD02A9EF7D"),
                N("Contacto"),
                N("Johel a vargas v"),
                N("Salir", clase="Button"),
            ]
        return []

    def _entrar(self) -> None:
        self.intentos_clave += 1
        if self.clave_correcta:
            self.inicio_cargado = True
            self.pantalla = "bienvenida"
        else:
            self.pantalla = "error_clave"

    def _elegir(self, nombre: str) -> Callable[[], None]:
        def elegir() -> None:
            self.entidad = nombre
            self.ir("importe")()

        return elegir

    def _confirmar(self) -> None:
        self.enviado = True
        self.ir("exito" if self.muestra_exito else "confirmacion")()

    def arbol(self) -> list[N]:
        """Lo que publica la accesibilidad: la pantalla actual, el inicio cargado debajo y las
        pantallas viejas de la vista web."""
        nodos = self.nodos(self.pantalla)
        if self.inicio_cargado and self.pantalla != "inicio":
            nodos += self.nodos("inicio")
        for vieja in self.viejas:
            nodos += self.nodos(vieja)
        return nodos

    def xml(self) -> str:
        nodos = "".join(
            f"<node text={quoteattr(n.texto)} content-desc={quoteattr(n.descripcion)}"
            f' resource-id="{n.recurso}" class="android.widget.{n.clase}" package="{n.paquete}"'
            f' enabled="{str(n.habilitado).lower()}"'
            f' clickable="{str(n.al_tocar is not None).lower()}"'
            f' bounds="[{n.limites[0]},{n.limites[1]}][{n.limites[2]},{n.limites[3]}]" />'
            for n in self.arbol()
        )
        return f"<?xml version='1.0' ?><hierarchy>{nodos}</hierarchy>"

    def captura(self) -> bytes:
        """Solo la bienvenida tiene el botón blanco encima de «Ir a mis productos»."""
        imagen = Image.new("RGB", (1080, 2340), (32, 33, 33))
        if self.pantalla == "bienvenida":
            imagen.paste((255, 255, 255), (91, 876, 988, 1032))
        salida = io.BytesIO()
        imagen.save(salida, format="PNG")
        return salida.getvalue()

    def __call__(self, comando: Sequence[str], espera: float) -> bytes:
        a = list(comando[1:])
        if a == ["get-state"]:
            return b"device\n"
        if a[0] == "exec-out" and "uiautomator" in a[1]:
            return self.xml().encode()
        if a[:2] == ["exec-out", "screencap"]:
            return self.captura()
        assert a[0] == "shell"
        if a[1:3] == ["input", "tap"]:
            x, y = int(a[3]), int(a[4])
            # Solo responde la pantalla de arriba: las viejas y el inicio de debajo no.
            for n in self.nodos(self.pantalla):
                x1, y1, x2, y2 = n.limites
                if x1 <= x <= x2 and y1 <= y <= y2 and n.al_tocar:
                    self.tocados.append(n.texto or n.descripcion)
                    n.al_tocar()
                    break
        elif a[1:3] == ["input", "text"]:
            texto = a[3].strip("'").replace("%s", " ")
            if self.pantalla == "ingreso":
                self.clave = texto
            elif self.pantalla == "contacto":
                self.numero = texto
            elif self.pantalla == "importe":
                self.importe = texto
        elif a[1:3] == ["dumpsys", "power"]:
            return b"mWakefulness=Awake"
        elif a[1:3] == ["dumpsys", "window"]:
            return b"isKeyguardShowing=false"
        elif a[1:3] == ["dumpsys", "input_method"]:
            return b"mInputShown=false"
        elif a[1] == "monkey":
            self.pantalla = "huella"
        return b""


class Tiempo:
    def __init__(self) -> None:
        self.ahora = 0.0

    def pausa(self, segundos: float) -> None:
        self.ahora += max(segundos, 0.5)

    def reloj(self) -> float:
        return self.ahora


def celular(bbva: BbvaFalso, simulacro: bool = False) -> CelularBbva:
    tiempo = Tiempo()
    return CelularBbva(ejecutor=bbva, pausa=tiempo.pausa, reloj=tiempo.reloj, simulacro=simulacro)


def plinear(
    bbva: BbvaFalso, entidad: str = "Yape", simulacro: bool = False
) -> tuple[Constancia, list[Paso]]:
    pasos: list[Paso] = []
    constancia = celular(bbva, simulacro).plinear(
        NUMERO, Decimal("1.00"), entidad, CLAVE, PIN, pasos.append
    )
    return constancia, pasos


def test_plinea_de_principio_a_fin_a_la_entidad_del_proveedor() -> None:
    bbva = BbvaFalso()

    constancia, pasos = plinear(bbva, "Yape")

    assert bbva.enviado
    assert (bbva.clave, bbva.numero, bbva.importe, bbva.entidad) == (CLAVE, NUMERO, "1", "Yape")
    assert pasos == [
        Paso.ABRIENDO,
        Paso.DESBLOQUEANDO,
        Paso.BUSCANDO,
        Paso.IMPORTE,
        Paso.ENVIANDO,
        Paso.CONSTANCIA,
    ]
    assert constancia.destinatario == "Johel a vargas v"
    assert constancia.importe == Decimal("1")
    # El «Plin» del inicio está en el árbol, pero se eligió la entidad del proveedor.
    assert "Yape" in bbva.tocados


def test_elige_plin_como_entidad_aunque_el_inicio_tenga_un_boton_plin() -> None:
    bbva = BbvaFalso()

    plinear(bbva, "Plin")

    assert bbva.entidad == "Plin"


def test_pasa_por_la_bienvenida_aunque_el_inicio_ya_este_debajo() -> None:
    bbva = BbvaFalso()

    plinear(bbva)

    assert "Ir a mis productos" in bbva.tocados


def test_el_simulacro_se_detiene_antes_de_confirmar() -> None:
    bbva = BbvaFalso()

    with pytest.raises(FalloCelular) as error:
        plinear(bbva, simulacro=True)

    assert error.value.codigo == "SIMULACRO"
    assert bbva.pantalla == "confirmacion"
    assert not bbva.enviado


def test_sin_saldo_no_sigue() -> None:
    bbva = BbvaFalso(saldo=Decimal("0"))

    with pytest.raises(FalloCelular) as error:
        plinear(bbva)

    assert error.value.codigo == "SALDO_INSUFICIENTE"
    assert not error.value.en_duda


def test_la_clave_se_escribe_una_sola_vez() -> None:
    bbva = BbvaFalso(clave_correcta=False)

    with pytest.raises(FalloCelular) as error:
        plinear(bbva)

    assert error.value.codigo == "CLAVE_RECHAZADA"
    assert bbva.intentos_clave == 1


def test_sin_la_billetera_del_proveedor_no_sigue() -> None:
    bbva = BbvaFalso(entidades=("Plin", "Bcp banco de crédito"))

    with pytest.raises(FalloCelular) as error:
        plinear(bbva, "Yape")

    assert error.value.codigo == "SIN_ENTIDAD_DESTINO"
    assert not bbva.enviado


def test_si_la_confirmacion_no_muestra_el_numero_no_confirma() -> None:
    bbva = BbvaFalso(numero_en_confirmacion="912 345 678")

    with pytest.raises(FalloCelular) as error:
        plinear(bbva)

    assert error.value.codigo == "NUMERO_NO_COINCIDE"
    assert not bbva.enviado


def test_con_comision_no_confirma() -> None:
    bbva = BbvaFalso(comision="Comisión: S/ 1.50")

    with pytest.raises(FalloCelular) as error:
        plinear(bbva)

    assert error.value.codigo == "PLIN_CON_COMISION"
    assert not bbva.enviado


def test_sin_operacion_exitosa_el_envio_queda_en_duda() -> None:
    bbva = BbvaFalso(muestra_exito=False)

    with pytest.raises(FalloCelular) as error:
        plinear(bbva)

    assert error.value.codigo == "ENVIO_EN_DUDA"
    assert error.value.en_duda
    assert bbva.enviado
