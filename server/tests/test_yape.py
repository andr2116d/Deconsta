"""Pagar con Yape: el manejo del celular contra un Yape simulado, sin ADB ni base de datos, y los
casos de uso con un celular falso."""

import io
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4
from xml.sax.saxutils import quoteattr

import pytest
from PIL import Image

from app.acceso.aplicacion.autenticar import SesionActiva
from app.acceso.dominio.errores import SinPermiso
from app.acceso.dominio.modelos import Rol, Usuario
from app.pagos.dominio.modelos import EstadoComprobante
from app.proveedores.dominio.modelos import CuentaBancaria, Moneda, TarjetaVerificada, TipoCuenta
from app.yape.aplicacion.yapeos import Yapeos
from app.yape.dominio.errores import (
    BilleteraNoRegistrada,
    CuentaPropia,
    CuotaYaYapeada,
    DatosBilleteraInvalidos,
    FalloCelular,
    RegistroPagosBloqueado,
    VerificacionFallida,
    YapeNoDisponible,
    YapeoEnCurso,
    YapeoNoEncontrado,
    YapeoSinPago,
    YapeSinConfigurar,
)
from app.yape.dominio.modelos import (
    BilleteraGuardada,
    Constancia,
    Destino,
    Envio,
    Paso,
    TitularBilletera,
    es_el_numero,
    importe_para_yape,
    leer_importe,
    titular_coincide,
)
from app.yape.dominio.puertos import Elemento as ElementoGuia
from app.yape.dominio.puertos import Indicacion, OrigenTarjeta
from app.yape.infraestructura.adb import CONSULTAS_POR_YAPEO, PAQUETE, CelularAdb

AHORA = datetime(2026, 12, 14, 22, 16, tzinfo=UTC)
NUMERO = "974772906"
CLAVE = "211602"
# Como el de Yape: los números cambian de lugar en cada ingreso.
TECLADO = "1349672580"


def test_importe_para_yape() -> None:
    assert importe_para_yape(Decimal("1")) == "1"
    assert importe_para_yape(Decimal("1.00")) == "1"
    assert importe_para_yape(Decimal("12.5")) == "12.50"
    assert importe_para_yape(Decimal("120.05")) == "120.05"


def test_leer_importe() -> None:
    assert leer_importe("1 soles") == Decimal("1")
    assert leer_importe("1,250.50") == Decimal("1250.50")
    assert leer_importe("Tu límite diario es S/ 2000") == Decimal("2000")
    assert leer_importe("") is None


def test_es_el_numero() -> None:
    assert es_el_numero("Nicolás UPAO, 974 772 906, ", NUMERO)
    assert es_el_numero("Nuevo número, 974 772 906, ", NUMERO)
    assert es_el_numero("+51974772906, 974 772 906, ", NUMERO)
    assert not es_el_numero("Abigail, 974 431 689, ", NUMERO)
    # Que termine igual no basta.
    assert not es_el_numero("Otro, 999 772 906, ", NUMERO)


# Yape simulado


@dataclass
class Elemento:
    texto: str = ""
    descripcion: str = ""
    recurso: str = ""
    clase: str = "TextView"
    habilitado: bool = True
    limites: tuple[int, int, int, int] = (0, 0, 0, 0)
    al_tocar: Callable[[], None] | None = None


@dataclass
class YapeFalso:
    """Las pantallas de Yape que recorre un yapeo, con lo que hace cada toque."""

    clave_correcta: bool = True
    muestra_constancia: bool = True
    resultado: str = "Nicolás UPAO, 974 772 906, "
    # Cuántas veces el teclado pierde el primer dígito del número al escribirlo.
    pierde_digito: int = 0
    # El resultado de la búsqueda: un contacto guardado o un número que no lo es.
    recurso_resultado: str = "contentContactItem"
    # Si el celular informa dónde están la barra de notificaciones y los botones del sistema.
    con_barras: bool = True
    limite_diario: str = "2000"
    # El celular: pantalla apagada, bloqueo con PIN y apps abiertas en Recientes.
    encendido: bool = True
    bloqueado: bool = False
    pin_correcto: bool = True
    pin: str = ""
    cerro_todo: bool = False
    # Una publicidad que aparece tras la clave, en vez del inicio.
    publicidad: bool = False
    # Cuántas lecturas dura «Validando datos» tras la clave.
    validando: int = 0
    pantalla: str = "escritorio"
    tocados: list[str] = field(default_factory=list)
    clave: str = ""
    textos: list[str] = field(default_factory=list)
    importe: str = "0"
    enviado: bool = False

    def elementos(self) -> list[Elemento]:
        p = self.pantalla
        if p == "bloqueo" or (self.bloqueado and p != "pin"):
            return [Elemento(descripcion="Dispositivo bloqueado", limites=(506, 117, 574, 185))]
        if p == "escritorio":
            return [Elemento(descripcion="Teléfono", limites=(0, 2000, 200, 2200))]
        if p == "recientes":
            return [
                Elemento(
                    "Cerrar todo",
                    recurso="com.sec.android.app.launcher:id/clear_all",
                    clase="Button",
                    limites=(273, 1764, 807, 1888),
                    al_tocar=self._cerrar_todo,
                )
            ]
        if p == "pin":
            teclas = [
                Elemento(
                    descripcion=d,
                    recurso=f"com.android.systemui:id/key{d}",
                    clase="ViewGroup",
                    limites=(100 * i, 900, 100 * i + 90, 1000),
                    al_tocar=lambda d=d: self._tecla_pin(d),  # type: ignore[misc]
                )
                for i, d in enumerate("1234567890")
            ]
            aceptar = Elemento(
                "OK",
                recurso="com.android.systemui:id/key_enter_text",
                limites=(716, 1554, 896, 1734),
                al_tocar=self._aceptar_pin,
            )
            return [Elemento("Introducir PIN", limites=(68, 670, 1012, 740)), *teclas, aceptar]
        if p == "validando":
            self.validando -= 1
            if self.validando <= 0:
                self.pantalla = "inicio"
            return [Elemento("Validando datos", limites=(100, 1000, 980, 1100))]
        if p == "publicidad":
            return [
                Elemento("¡Nuevas promos para ti!", limites=(100, 400, 980, 500)),
                Elemento(
                    "Yapear ahora",
                    clase="Button",
                    limites=(100, 1500, 980, 1600),
                    al_tocar=self._ir("buscar"),
                ),
                Elemento(
                    descripcion="Cerrar",
                    clase="Button",
                    limites=(948, 167, 1016, 235),
                    al_tocar=self._ir("inicio"),
                ),
            ]
        if p == "huella":
            return [
                Elemento("Confirma tu dato biométrico", limites=(226, 1592, 853, 1658)),
                Elemento(
                    "CANCELAR",
                    recurso="com.samsung.android.biometrics.app.setting:id/button_negative",
                    clase="Button",
                    limites=(360, 1769, 721, 1870),
                    al_tocar=self._a_clave,
                ),
            ]
        if p == "clave":
            teclas = [
                Elemento(
                    d,
                    limites=(100 * i, 1500, 100 * i + 90, 1600),
                    al_tocar=lambda d=d: self._tecla(d),  # type: ignore[misc]
                )
                for i, d in enumerate(TECLADO)
            ]
            return [Elemento("Ingresa tu clave", limites=(0, 600, 1080, 700)), *teclas]
        if p == "inicio":
            return [
                Elemento(descripcion="Escanear QR", clase="Button", limites=(50, 1983, 515, 2131)),
                Elemento(
                    descripcion="Yapear",
                    clase="Button",
                    limites=(565, 1983, 1030, 2131),
                    al_tocar=self._ir("buscar"),
                ),
            ]
        if p in ("buscar", "resultados"):
            campo = Elemento(
                self.textos[-1] if p == "resultados" else "",
                recurso="textfield-filtrar-contacto",
                clase="EditText",
                limites=(50, 432, 1030, 567),
            )
            if p == "buscar":
                return [campo]
            # Con el número incompleto, Yape no muestra a nadie.
            completo = len(re.sub(r"\D", "", self.textos[-1])) == 9
            return [
                campo,
                Elemento(
                    descripcion=self.resultado if completo else "",
                    recurso=self.recurso_resultado,
                    clase="Button",
                    limites=(0, 612, 1080, 852),
                    al_tocar=self._ir("importe"),
                ),
            ]
        if p == "importe":
            return [
                Elemento("Yapear a", limites=(169, 133, 911, 208)),
                Elemento("Nicolas Rom*", limites=(312, 314, 768, 413)),
                Elemento(descripcion="Soles a yapear", clase="View", limites=(74, 569, 1006, 743)),
                Elemento(self.importe, clase="EditText", limites=(517, 569, 652, 743)),
                Elemento(
                    f"Tu límite diario es S/ {self.limite_diario}", limites=(284, 743, 797, 822)
                ),
                Elemento(
                    descripcion="Yapear",
                    clase="Button",
                    habilitado=self.importe not in ("", "0"),
                    limites=(565, 1110, 1030, 1258),
                    al_tocar=self._enviar,
                ),
            ]
        if p == "enviando":
            return [Elemento(descripcion="Cargando", clase="View", limites=(0, 0, 1080, 2340))]
        assert p == "constancia"
        return [
            Elemento(descripcion="Cerrar", clase="View", limites=(948, 167, 1016, 235)),
            Elemento("¡Yapeaste!", limites=(100, 631, 725, 703)),
            Elemento(self.importe, f"{self.importe} soles", limites=(203, 744, 289, 918)),
            Elemento("Nicolas Rom*", limites=(100, 930, 481, 1002)),
            Elemento("14 dic. 2026", limites=(162, 1027, 408, 1078)),
            Elemento("Más en Yape", limites=(87, 1875, 373, 1933)),
        ]

    def paquete(self) -> str:
        """Como en el celular: la huella la pide una ventana del sistema, no Yape."""
        if self.pantalla == "huella":
            return "com.samsung.android.biometrics.app.setting"
        return PAQUETE

    def _ir(self, pantalla: str) -> Callable[[], None]:
        def ir() -> None:
            self.pantalla = pantalla

        return ir

    def _cerrar_todo(self) -> None:
        self.cerro_todo = True
        self.pantalla = "escritorio"

    def _tecla_pin(self, digito: str) -> None:
        self.pin += digito

    def _aceptar_pin(self) -> None:
        if self.pin_correcto:
            self.bloqueado = False
            self.pantalla = "escritorio"

    def _a_clave(self) -> None:
        self.pantalla = "clave"

    def _tecla(self, digito: str) -> None:
        self.clave += digito
        if len(self.clave) == 6 and self.clave_correcta:
            self.pantalla = (
                "publicidad" if self.publicidad else "validando" if self.validando else "inicio"
            )

    def _enviar(self) -> None:
        self.enviado = True
        self.pantalla = "constancia" if self.muestra_constancia else "enviando"

    def xml(self) -> str:
        nodos = "".join(
            f"<node text={quoteattr(e.texto)} content-desc={quoteattr(e.descripcion)}"
            f' resource-id="{e.recurso}" class="android.widget.{e.clase}"'
            f' package="{self.paquete()}" enabled="{str(e.habilitado).lower()}"'
            f' bounds="[{e.limites[0]},{e.limites[1]}][{e.limites[2]},{e.limites[3]}]" />'
            for e in self.elementos()
        )
        cabecera = "<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>"
        return f"{cabecera}<hierarchy>{nodos}</hierarchy>"

    def __call__(self, comando: Sequence[str], espera: float) -> bytes:
        argumentos = list(comando[1:])
        if argumentos == ["get-state"]:
            return b"device\n"
        if argumentos[0] == "exec-out" and "uiautomator" in argumentos[1]:
            return self.xml().encode()
        if argumentos[:2] == ["exec-out", "screencap"]:
            salida = io.BytesIO()
            Image.new("RGB", (1080, 2340), "purple").save(salida, format="PNG")
            return salida.getvalue()
        assert argumentos[0] == "shell"
        if argumentos[1:3] == ["input", "tap"]:
            x, y = int(argumentos[3]), int(argumentos[4])
            for elemento in self.elementos():
                x1, y1, x2, y2 = elemento.limites
                if x1 <= x <= x2 and y1 <= y <= y2 and elemento.al_tocar:
                    self.tocados.append(elemento.texto or elemento.descripcion)
                    elemento.al_tocar()
                    break
        elif argumentos[1:3] == ["input", "text"]:
            texto = argumentos[3]
            if self.pantalla in ("buscar", "resultados") and self.pierde_digito:
                self.pierde_digito -= 1
                texto = texto[1:]
            self.textos.append(texto)
            if self.pantalla == "buscar":
                self.pantalla = "resultados"
            elif self.pantalla == "importe":
                self.importe = argumentos[3]
        elif argumentos[1:3] == ["input", "keyevent"] and "KEYCODE_DEL" in argumentos:
            self.importe = ""
        elif argumentos[1:3] == ["dumpsys", "window"]:
            barras = (
                "InsetsSource id=1 type=statusBars frame=[0,0][1080,101] visible=true\n"
                "InsetsSource id=2 type=navigationBars frame=[0,2205][1080,2340] visible=true\n"
                if self.con_barras
                else ""
            )
            return f"{barras}isKeyguardShowing={str(self.bloqueado).lower()}".encode()
        elif argumentos[1:3] == ["dumpsys", "power"]:
            return f"mWakefulness={'Awake' if self.encendido else 'Dozing'}".encode()
        elif argumentos[1:3] == ["input", "keyevent"]:
            tecla = argumentos[3]
            if tecla == "KEYCODE_WAKEUP":
                self.encendido = True
            elif tecla == "KEYCODE_APP_SWITCH" and not self.bloqueado:
                self.pantalla = "recientes"
            elif tecla == "KEYCODE_HOME" and not self.bloqueado:
                self.pantalla = "escritorio"
        elif argumentos[1:3] == ["input", "swipe"]:
            if self.bloqueado and self.encendido:
                self.pantalla = "pin"
        elif argumentos[1] == "monkey" and not self.bloqueado:
            self.pantalla = "huella"
        return b""


class Tiempo:
    """Un reloj que solo avanza con las pausas: las esperas vencen sin dormir."""

    def __init__(self) -> None:
        self.ahora = 0.0

    def pausa(self, segundos: float) -> None:
        self.ahora += max(segundos, 0.5)

    def reloj(self) -> float:
        return self.ahora


def celular(yape: YapeFalso, guia: "GuiaFalsa | None" = None) -> CelularAdb:
    tiempo = Tiempo()
    return CelularAdb(ejecutor=yape, pausa=tiempo.pausa, reloj=tiempo.reloj, guia=guia)


@dataclass
class GuiaFalsa:
    """Indica tocar el elemento con ese texto o descripción, y anota lo que recibió."""

    tocar: str
    consultas: list[list[ElementoGuia]] = field(default_factory=list)

    def indicar(self, objetivo: str, elementos: list[ElementoGuia]) -> Indicacion | None:
        self.consultas.append(elementos)
        indice = next(i for i, e in enumerate(elementos) if self.tocar in (e.texto, e.descripcion))
        return Indicacion("tocar", indice, "Quita lo que estorba.")


def test_yapea_de_principio_a_fin() -> None:
    yape = YapeFalso()
    pasos: list[Paso] = []

    constancia = celular(yape).yapear(NUMERO, Decimal("1.00"), CLAVE, pasos.append)

    assert yape.enviado
    assert yape.clave == CLAVE
    assert yape.textos == [NUMERO, "1"]
    assert pasos == [
        Paso.ABRIENDO,
        Paso.DESBLOQUEANDO,
        Paso.BUSCANDO,
        Paso.IMPORTE,
        Paso.ENVIANDO,
        Paso.CONSTANCIA,
    ]
    assert constancia.destinatario == "Nicolas Rom*"
    assert constancia.importe == Decimal("1")
    # Sin la publicidad de debajo.
    with Image.open(io.BytesIO(constancia.imagen)) as imagen:
        assert imagen.height < 1875


def test_la_constancia_sale_sin_la_barra_de_notificaciones_ni_los_botones() -> None:
    yape = YapeFalso()

    constancia = celular(yape).yapear(NUMERO, Decimal("1.00"), CLAVE, lambda _: None)

    # Desde debajo de la barra (101) hasta antes de la publicidad (1875 - 24).
    with Image.open(io.BytesIO(constancia.imagen)) as imagen:
        assert imagen.height == 1851 - 101


def test_sin_medidas_de_las_barras_recorta_una_proporcion() -> None:
    yape = YapeFalso(con_barras=False)

    constancia = celular(yape).yapear(NUMERO, Decimal("1.00"), CLAVE, lambda _: None)

    with Image.open(io.BytesIO(constancia.imagen)) as imagen:
        assert imagen.height == 1851 - round(2340 * 0.045)


def test_el_simulacro_no_toca_yapear() -> None:
    yape = YapeFalso()
    tiempo = Tiempo()
    simulacro = CelularAdb(ejecutor=yape, pausa=tiempo.pausa, reloj=tiempo.reloj, simulacro=True)

    with pytest.raises(FalloCelular) as error:
        simulacro.yapear(NUMERO, Decimal("1"), CLAVE, lambda _: None)

    assert error.value.codigo == "SIMULACRO"
    assert yape.importe == "1"
    assert not yape.enviado


def test_no_yapea_si_el_numero_no_es_el_del_proveedor() -> None:
    yape = YapeFalso(resultado="Abigail, 974 431 689, ")

    with pytest.raises(FalloCelular) as error:
        celular(yape).yapear(NUMERO, Decimal("1"), CLAVE, lambda _: None)

    assert error.value.codigo == "NUMERO_NO_ENCONTRADO"
    assert not error.value.en_duda
    assert not yape.enviado


def test_si_yape_pierde_un_digito_vuelve_a_escribir_el_numero() -> None:
    yape = YapeFalso(pierde_digito=1)

    celular(yape).yapear(NUMERO, Decimal("1.00"), CLAVE, lambda _: None)

    assert yape.textos[:2] == [NUMERO[1:], NUMERO]
    assert yape.enviado


def test_si_yape_nunca_toma_el_numero_no_envia_nada() -> None:
    yape = YapeFalso(pierde_digito=5)

    with pytest.raises(FalloCelular) as error:
        celular(yape).yapear(NUMERO, Decimal("1"), CLAVE, lambda _: None)

    assert error.value.codigo == "NUMERO_NO_ESCRITO"
    assert not yape.enviado


def test_encuentra_un_numero_que_no_es_un_contacto_guardado() -> None:
    yape = YapeFalso(resultado="Yapear a 974 772 906", recurso_resultado="resultado-numero")

    celular(yape).yapear(NUMERO, Decimal("1.00"), CLAVE, lambda _: None)

    assert yape.enviado


def test_cierra_todo_antes_de_abrir_yape() -> None:
    yape = YapeFalso()

    celular(yape).yapear(NUMERO, Decimal("1"), CLAVE, lambda _: None)

    assert yape.cerro_todo
    assert yape.tocados[:2] == ["Cerrar todo", "CANCELAR"]


def test_con_la_pantalla_apagada_y_bloqueada_la_enciende_y_la_desbloquea() -> None:
    yape = YapeFalso(encendido=False, bloqueado=True)

    celular(yape).yapear(NUMERO, Decimal("1"), CLAVE, lambda _: None)

    # El PIN del celular es la clave de Yape.
    assert yape.pin == CLAVE
    assert not yape.bloqueado
    assert yape.cerro_todo
    assert yape.enviado


def test_si_el_pin_no_desbloquea_no_lo_reintenta() -> None:
    yape = YapeFalso(bloqueado=True, pin_correcto=False)

    with pytest.raises(FalloCelular) as error:
        celular(yape).yapear(NUMERO, Decimal("1"), CLAVE, lambda _: None)

    assert error.value.codigo == "PIN_CELULAR_RECHAZADO"
    assert yape.pin == CLAVE
    assert not yape.enviado


def test_el_guia_quita_una_publicidad_que_no_se_conoce() -> None:
    yape = YapeFalso(publicidad=True)
    guia = GuiaFalsa("Cerrar")

    celular(yape, guia).yapear(NUMERO, Decimal("1"), CLAVE, lambda _: None)

    assert yape.enviado
    assert len(guia.consultas) == 1
    # El guía no ve dígitos.
    assert not any(c.isdigit() for e in guia.consultas[0] for c in e.texto + e.descripcion)


def test_el_guia_no_puede_tocar_lo_que_mueve_dinero() -> None:
    yape = YapeFalso(publicidad=True)
    guia = GuiaFalsa("Yapear ahora")

    with pytest.raises(FalloCelular) as error:
        celular(yape, guia).yapear(NUMERO, Decimal("1"), CLAVE, lambda _: None)

    assert error.value.codigo == "YAPE_NO_INGRESO"
    assert "Yapear ahora" not in yape.tocados
    # Se le consulta lo menos posible.
    assert 1 <= len(guia.consultas) <= CONSULTAS_POR_YAPEO
    assert not yape.enviado


def test_una_pantalla_de_carga_no_se_le_consulta_al_guia() -> None:
    # Más que lo que se espera antes de pedir ayuda.
    yape = YapeFalso(validando=15)
    guia = GuiaFalsa("Cerrar")

    celular(yape, guia).yapear(NUMERO, Decimal("1"), CLAVE, lambda _: None)

    assert yape.enviado
    assert guia.consultas == []


def test_sin_guia_una_pantalla_desconocida_detiene_el_yapeo() -> None:
    yape = YapeFalso(publicidad=True)

    with pytest.raises(FalloCelular) as error:
        celular(yape).yapear(NUMERO, Decimal("1"), CLAVE, lambda _: None)

    assert error.value.codigo == "YAPE_NO_INGRESO"
    assert not yape.enviado


def test_escribe_la_clave_una_sola_vez() -> None:
    yape = YapeFalso(clave_correcta=False)

    with pytest.raises(FalloCelular) as error:
        celular(yape).yapear(NUMERO, Decimal("1"), CLAVE, lambda _: None)

    assert error.value.codigo == "CLAVE_RECHAZADA"
    assert len(yape.clave) == 6
    assert not yape.enviado


def test_sin_clave_no_entra() -> None:
    yape = YapeFalso()

    with pytest.raises(FalloCelular) as error:
        celular(yape).yapear(NUMERO, Decimal("1"), "", lambda _: None)

    assert error.value.codigo == "SIN_CLAVE"


def test_no_pasa_el_limite_diario() -> None:
    yape = YapeFalso()

    with pytest.raises(FalloCelular) as error:
        celular(yape).yapear(NUMERO, Decimal("2500"), CLAVE, lambda _: None)

    assert error.value.codigo == "SUPERA_LIMITE_YAPE"
    assert not yape.enviado


def test_sin_constancia_el_envio_queda_en_duda() -> None:
    yape = YapeFalso(muestra_constancia=False)

    with pytest.raises(FalloCelular) as error:
        celular(yape).yapear(NUMERO, Decimal("1"), CLAVE, lambda _: None)

    assert error.value.codigo == "ENVIO_EN_DUDA"
    assert error.value.en_duda
    assert yape.enviado


# Casos de uso

GERENTE_ID = uuid4()
DEUDA = uuid4()


def sesion(rol: Rol = Rol.ASISTENTE) -> SesionActiva:
    gerente = rol is Rol.GERENTE
    usuario = Usuario(
        id=GERENTE_ID if gerente else uuid4(),
        rol=rol,
        gerente_id=None if gerente else GERENTE_ID,
        nombre_usuario="ana",
        nombres="Ana",
        contrasena_hash="",
        debe_cambiar_contrasena=False,
        contrasena_actualizada_en=AHORA,
        ultimo_ingreso_en=AHORA,
        intentos_fallidos=0,
        bloqueada_en=None,
    )
    return SesionActiva(sesion_id=uuid4(), usuario=usuario)


@dataclass
class Destinos:
    bloqueado: bool = False
    # Con qué puede cobrar el proveedor, en orden: su billetera y su cuenta del BCP.
    billetera: str | None = "yape"
    cuenta_bcp: bool = False
    importe: Decimal = Decimal("1")

    def destinos(self, gerente_id: UUID, deuda_id: UUID, cuota: int | None) -> list[Destino]:
        assert gerente_id == GERENTE_ID
        opciones = []
        if self.billetera:
            opciones.append(
                Destino(
                    deuda_id,
                    cuota or 1,
                    "Factura de prueba",
                    "Proveedor",
                    NUMERO,
                    self.importe,
                    self.billetera,
                )
            )
        if self.cuenta_bcp:
            opciones.append(
                Destino(
                    deuda_id,
                    cuota or 1,
                    "Factura de prueba",
                    "Útiles La Pizarra",
                    CUENTA_PROVEEDOR,
                    self.importe,
                    "bcp",
                    ("Útiles La Pizarra S.A.C.",),
                )
            )
        return opciones

    def registro_bloqueado(self, usuario_id: UUID) -> bool:
        return self.bloqueado


@dataclass
class Billeteras:
    """tipo -> (celular, clave) de cada gerente."""

    guardadas: dict[UUID, dict[str, tuple[str, str | None]]] = field(
        default_factory=lambda: {GERENTE_ID: {"yape": ("987654321", CLAVE)}}
    )

    def listar(self, gerente_id: UUID) -> list[BilleteraGuardada]:
        return [
            BilleteraGuardada(tipo, numero, clave is not None, AHORA)
            for tipo, (numero, clave) in self.guardadas.get(gerente_id, {}).items()
        ]

    def clave(self, gerente_id: UUID, tipo: str) -> str | None:
        return self.guardadas.get(gerente_id, {}).get(tipo, ("", None))[1]

    def guardar(
        self, gerente_id: UUID, tipo: str, numero: str, clave: str | None, ahora: datetime
    ) -> None:
        propias = self.guardadas.setdefault(gerente_id, {})
        propias[tipo] = (numero, clave or propias.get(tipo, ("", None))[1])

    def quitar(self, gerente_id: UUID, tipo: str) -> bool:
        return self.guardadas.get(gerente_id, {}).pop(tipo, None) is not None


@dataclass
class CelularFalso:
    fallo: FalloCelular | None = None
    fallar_en: Paso = Paso.BUSCANDO
    claves: list[str] = field(default_factory=list)
    imagen: bytes = b"png"

    def conectado(self) -> bool:
        return True

    def yapear(
        self, numero: str, importe: Decimal, clave: str, avance: Callable[[Paso], None]
    ) -> Constancia:
        self.claves.append(clave)
        for paso in Paso:
            if self.fallo and paso is self.fallar_en:
                raise self.fallo
            avance(paso)
            if paso is Paso.CONSTANCIA:
                break
        return Constancia(self.imagen, "Nicolas Rom*", importe)


@dataclass
class SubidaFalsa:
    falla: bool = False
    subidos: list[tuple[Any, ...]] = field(default_factory=list)

    def ejecutar(self, *argumentos: Any) -> Any:
        if self.falla:
            raise RuntimeError("sin bucket")
        self.subidos.append(argumentos)
        return SimpleNamespace(id=uuid4())


@dataclass
class RevisionFalsa:
    estado: EstadoComprobante = EstadoComprobante.LISTO
    # Si ya se leyó la constancia (en modo prueba queda lista antes de leerse).
    leida: bool = True

    def ejecutar(self, sesion: SesionActiva, comprobante_id: UUID) -> Any:
        datos = SimpleNamespace() if self.leida else None
        return SimpleNamespace(comprobante=SimpleNamespace(estado=self.estado, datos=datos))


@dataclass
class RegistroFalso:
    registrados: list[dict[str, Any]] = field(default_factory=list)

    def ejecutar(
        self, sesion: SesionActiva, deuda_id: UUID, cuota: int, ids: list[UUID], **opciones: Any
    ) -> Any:
        self.registrados.append({"deuda_id": deuda_id, "cuota": cuota, "ids": ids, **opciones})
        return SimpleNamespace(pago=SimpleNamespace(id=uuid4()))


@dataclass
class Casos:
    yapeos: Yapeos
    pendientes: list[Callable[[], None]]
    celular: CelularFalso
    subida: SubidaFalsa
    billeteras: Billeteras
    registro: RegistroFalso


@dataclass
class CelularPlinFalso:
    """BBVA: anota con qué se plineó."""

    plineos: list[tuple[str, str, str]] = field(default_factory=list)

    def conectado(self) -> bool:
        return True

    def plinear(
        self,
        numero: str,
        importe: Decimal,
        entidad: str,
        clave: str,
        pin: str,
        avance: Callable[[Paso], None],
    ) -> Constancia:
        self.plineos.append((entidad, clave, pin))
        for paso in (Paso.ABRIENDO, Paso.ENVIANDO, Paso.CONSTANCIA):
            avance(paso)
        return Constancia(b"png", "Johel a vargas v", importe)


CUENTA_PROVEEDOR = "19312345678055"
CUENTA_GERENTE = "57003860591040"


@dataclass
class CelularBcpFalso:
    """La app del BCP: anota a qué cuenta y con qué clave se transfirió."""

    transferencias: list[tuple[str, tuple[str, ...], str, str]] = field(default_factory=list)
    imagen: bytes = b"jpg"
    origenes: list[str] = field(default_factory=list)
    # Las tarjetas del titular en su banca: lo que devuelve verificar_tarjeta, o el fallo.
    tarjeta: TarjetaVerificada | None = None
    fallo_tarjeta: FalloCelular | None = None
    verificaciones: list[tuple[str, int, int, str, str, str]] = field(default_factory=list)
    # Las cuentas del titular en su banca: número → nombre completo del titular.
    titular_cuentas: dict[str, str] = field(default_factory=dict)
    verificaciones_cuenta: list[tuple[str, str | None, str, str]] = field(default_factory=list)

    def conectado(self) -> bool:
        return True

    def verificar_tarjeta(
        self, numero: str, vence_mes: int, vence_anio: int, cvv: str, clave: str, pin: str
    ) -> TarjetaVerificada | None:
        self.verificaciones.append((numero, vence_mes, vence_anio, cvv, clave, pin))
        if self.fallo_tarjeta is not None:
            raise self.fallo_tarjeta
        return self.tarjeta

    def verificar_cuenta(self, numero: str, cci: str | None, clave: str, pin: str) -> str | None:
        self.verificaciones_cuenta.append((numero, cci, clave, pin))
        if self.fallo_tarjeta is not None:
            raise self.fallo_tarjeta
        return self.titular_cuentas.get(numero)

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
        self.origenes.append(origen)
        self.transferencias.append((cuenta, titulares, clave, pin))
        for paso in (Paso.ABRIENDO, Paso.ENVIANDO, Paso.CONSTANCIA):
            avance(paso)
        return Constancia(self.imagen, "UTILES LA PIZARRA SAC", importe, "jpg", "02354845")


@dataclass
class CuentasFalsas:
    """La cuenta bancaria del gerente y su clave de internet."""

    cuenta_: CuentaBancaria | None = None
    clave_: str | None = None
    clave_tarjeta_: str | None = None
    origen_tarjeta_: OrigenTarjeta | None = None
    tarjeta_: bool = False

    def cuenta(self, gerente_id: UUID) -> CuentaBancaria | None:
        return self.cuenta_

    def clave(self, gerente_id: UUID) -> str | None:
        return self.clave_

    def clave_tarjeta(self, gerente_id: UUID) -> str | None:
        return self.clave_tarjeta_

    def origen_tarjeta(self, gerente_id: UUID) -> OrigenTarjeta | None:
        return self.origen_tarjeta_

    def tarjeta_registrada(self, gerente_id: UUID) -> bool:
        return self.tarjeta_


def cuenta_bcp(numero: str = CUENTA_GERENTE, moneda: Moneda = Moneda.SOLES) -> CuentaBancaria:
    return CuentaBancaria("BCP", TipoCuenta.AHORROS, moneda, numero)


@dataclass
class SipFalso:
    """Lo que Sip dice de cada número: titular y billeteras."""

    titulares: dict[str, TitularBilletera] = field(default_factory=dict)
    falla: bool = False
    consultas: list[tuple[str, str]] = field(default_factory=list)

    def titular_de(self, numero: str, pin: str) -> TitularBilletera:
        self.consultas.append((numero, pin))
        if self.falla:
            raise FalloCelular("SIP_NO_ABRIO", "Sip no se abrió.")
        return self.titulares.get(numero, TitularBilletera(None))


@dataclass
class NombresFalsos:
    nombre: str | None = "Johel Andreé Vargas Villanueva"

    def nombre_completo(self, gerente_id: UUID) -> str | None:
        return self.nombre


def armar(
    celular: CelularFalso | None = None,
    subida: SubidaFalsa | None = None,
    revision: RevisionFalsa | None = None,
    destinos: Destinos | None = None,
    celular_plin: CelularPlinFalso | None = None,
    celular_bcp: CelularBcpFalso | None = None,
    cuentas: CuentasFalsas | None = None,
    sip: SipFalso | None = None,
) -> Casos:
    pendientes: list[Callable[[], None]] = []
    celular = celular or CelularFalso()
    subida = subida or SubidaFalsa()
    billeteras = Billeteras()
    registro = RegistroFalso()
    casos = Yapeos(
        celular,
        destinos or Destinos(),
        billeteras,
        subida,  # type: ignore[arg-type]
        revision or RevisionFalsa(),  # type: ignore[arg-type]
        registro,  # type: ignore[arg-type]
        lambda: AHORA,
        celular_plin=celular_plin,
        celular_bcp=celular_bcp,
        cuentas=cuentas,
        verificador=sip,
        nombres=NombresFalsos(),
        lanzar=pendientes.append,
    )
    return Casos(casos, pendientes, celular, subida, billeteras, registro)


def test_un_proveedor_con_plin_se_paga_desde_bbva() -> None:
    bbva = CelularPlinFalso()
    casos = armar(destinos=Destinos(billetera="plin"), celular_plin=bbva)
    casos.billeteras.guardadas[GERENTE_ID]["plin"] = ("974772906", "Clave-BBVA")

    yapeo = casos.yapeos.iniciar(sesion(), DEUDA, 1)
    casos.pendientes.pop()()

    # A la billetera Plin del proveedor, con la clave de BBVA; el PIN del celular es el de Yape.
    assert bbva.plineos == [("Plin", "Clave-BBVA", CLAVE)]
    assert casos.celular.claves == []
    assert (yapeo.paso, yapeo.envio) == (Paso.LISTO, Envio.SI)


def test_sin_plin_del_gerente_no_se_paga_a_un_proveedor_con_plin() -> None:
    casos = armar(destinos=Destinos(billetera="plin"), celular_plin=CelularPlinFalso())

    assert not casos.yapeos.configurado(sesion(), "plin")
    with pytest.raises(YapeSinConfigurar) as error:
        casos.yapeos.iniciar(sesion(), DEUDA, 1)
    # Genérico: nunca nombra el medio.
    assert "configuró sus medios de pago" in error.value.mensaje


def test_un_proveedor_con_cuenta_bcp_se_paga_por_transferencia_desde_la_cuenta_del_gerente() -> (
    None
):
    bcp = CelularBcpFalso()
    casos = armar(
        destinos=Destinos(billetera=None, cuenta_bcp=True),
        celular_bcp=bcp,
        cuentas=CuentasFalsas(cuenta_bcp(), "654321"),
    )

    asistente = sesion()
    assert casos.yapeos.destino(asistente, DEUDA, None).numero_visible == "Cta. •••• 8055"
    assert casos.yapeos.configurado(asistente, "bcp")
    yapeo = casos.yapeos.iniciar(asistente, DEUDA, 1)
    casos.pendientes.pop()()

    # A la cuenta del proveedor, comprobando su titular; con la clave de internet del gerente, y
    # el celular se desbloquea con la clave de Yape.
    assert bcp.transferencias == [
        (CUENTA_PROVEEDOR, ("Útiles La Pizarra S.A.C.",), "654321", CLAVE)
    ]
    assert bcp.origenes == [CUENTA_GERENTE]
    assert (yapeo.paso, yapeo.envio, yapeo.operacion) == (Paso.LISTO, Envio.SI, "02354845")
    # La constancia del BCP es un JPG: se sube como tal.
    [subido] = casos.subida.subidos
    assert subido[4].startswith("bcp-") and subido[4].endswith(".jpg")
    casos.yapeos.registrar_pago(asistente, yapeo.id)
    assert casos.registro.registrados[0]["medio"] == "transferencia BCP"


def test_con_billetera_y_cuenta_se_paga_con_lo_que_configuro_el_gerente() -> None:
    bcp = CelularBcpFalso()
    casos = armar(
        destinos=Destinos(billetera="plin", cuenta_bcp=True),
        celular_plin=CelularPlinFalso(),
        celular_bcp=bcp,
        cuentas=CuentasFalsas(cuenta_bcp(), "654321"),
    )

    # El proveedor tiene Plin, pero el gerente no registró su Plin: se paga por su cuenta BCP.
    assert casos.yapeos.destino(sesion(), DEUDA, None).billetera == "bcp"
    casos.yapeos.iniciar(sesion(), DEUDA, 1)
    casos.pendientes.pop()()
    assert len(bcp.transferencias) == 1


def test_sin_cuenta_bcp_con_clave_no_se_transfiere() -> None:
    for cuentas in (
        CuentasFalsas(),
        CuentasFalsas(cuenta_bcp(), None),
        CuentasFalsas(cuenta_bcp(moneda=Moneda.DOLARES), "654321"),
        CuentasFalsas(CuentaBancaria("BBVA", TipoCuenta.AHORROS, Moneda.SOLES, "1"), "654321"),
    ):
        casos = armar(
            destinos=Destinos(billetera=None, cuenta_bcp=True),
            celular_bcp=CelularBcpFalso(),
            cuentas=cuentas,
        )

        assert not casos.yapeos.configurado(sesion(), "bcp")
        with pytest.raises(YapeSinConfigurar) as error:
            casos.yapeos.iniciar(sesion(), DEUDA, 1)
        assert "configuró sus medios de pago" in error.value.mensaje


def test_no_se_transfiere_a_la_misma_cuenta_del_gerente() -> None:
    casos = armar(
        destinos=Destinos(billetera=None, cuenta_bcp=True),
        celular_bcp=CelularBcpFalso(),
        cuentas=CuentasFalsas(cuenta_bcp(CUENTA_PROVEEDOR), "654321"),
    )

    with pytest.raises(CuentaPropia):
        casos.yapeos.iniciar(sesion(), DEUDA, 1)


@pytest.mark.parametrize(
    ("titular", "nombres", "coincide"),
    [
        ("UTILES LA PIZARRA SAC", ("Útiles La Pizarra S.A.C.",), True),
        ("UTILES LA PIZARR", ("Útiles La Pizarra S.A.C.",), True),
        ("Nicolas Romero C", ("Nicolás Romero Castillo",), True),
        ("Romero Castillo N.", ("Nicolás Romero Castillo",), True),
        ("INVERSIONES PEREZ SAC", ("Inversiones Romero S.A.C.",), False),
        ("Nicolas Perez C", ("Nicolás Romero Castillo",), False),
        ("JUAN QUISPE", ("Útiles La Pizarra S.A.C.", "Útiles La Pizarra", "Juan Quispe"), True),
        ("", ("Útiles La Pizarra S.A.C.",), False),
    ],
)
def test_el_titular_que_muestra_el_banco_debe_ser_el_proveedor(
    titular: str, nombres: tuple[str, ...], coincide: bool
) -> None:
    assert titular_coincide(titular, nombres) is coincide


def test_la_asistente_yapea_con_la_clave_del_gerente() -> None:
    casos = armar()

    yapeo = casos.yapeos.iniciar(sesion(), DEUDA, 1)
    casos.pendientes.pop()()

    assert casos.celular.claves == [CLAVE]
    assert yapeo.paso is Paso.LISTO
    assert yapeo.envio is Envio.SI
    assert yapeo.comprobante_id is not None
    assert casos.subida.subidos[0][1:3] == (DEUDA, 1)


def test_el_pago_del_yapeo_queda_confirmado() -> None:
    casos = armar()
    asistente = sesion()
    yapeo = casos.yapeos.iniciar(asistente, DEUDA, 1)
    casos.pendientes.pop()()

    casos.yapeos.registrar_pago(asistente, yapeo.id)

    assert casos.registro.registrados == [
        {
            "deuda_id": DEUDA,
            "cuota": 1,
            "ids": [yapeo.comprobante_id],
            "omitir_verificacion": False,
            "por_yapeo": True,
            "medio": "Yape",
        }
    ]
    assert yapeo.pago_id is not None


def test_el_pago_se_registra_solo_al_terminar_y_no_se_registra_dos_veces() -> None:
    casos = armar(revision=RevisionFalsa(leida=False))
    asistente = sesion()
    yapeo = casos.yapeos.iniciar(asistente, DEUDA, 1)

    casos.pendientes.pop()()

    # Registrado sin que la pantalla lo pida; la constancia aún sin leer no lo impide.
    assert [r["omitir_verificacion"] for r in casos.registro.registrados] == [True]
    primero = yapeo.pago_id
    casos.yapeos.registrar_pago(asistente, yapeo.id)
    assert len(casos.registro.registrados) == 1
    assert yapeo.pago_id == primero


def test_si_la_revision_no_acepta_la_constancia_se_registra_igual() -> None:
    casos = armar(revision=RevisionFalsa(EstadoComprobante.ILEGIBLE))
    asistente = sesion()
    yapeo = casos.yapeos.iniciar(asistente, DEUDA, 1)
    casos.pendientes.pop()()

    casos.yapeos.registrar_pago(asistente, yapeo.id)

    assert casos.registro.registrados[0]["omitir_verificacion"] is True


def test_sin_constancia_no_hay_pago_que_registrar() -> None:
    casos = armar(CelularFalso(FalloCelular("NUMERO_NO_ENCONTRADO", "No está.")))
    asistente = sesion()
    yapeo = casos.yapeos.iniciar(asistente, DEUDA, 1)
    casos.pendientes.pop()()

    with pytest.raises(YapeoSinPago):
        casos.yapeos.registrar_pago(asistente, yapeo.id)


def test_si_no_se_sube_queda_la_captura() -> None:
    casos = armar(subida=SubidaFalsa(falla=True))
    asistente = sesion()

    yapeo = casos.yapeos.iniciar(asistente, DEUDA, 1)
    casos.pendientes.pop()()

    assert yapeo.paso is Paso.LISTO
    assert yapeo.comprobante_id is None
    assert casos.yapeos.captura(asistente, yapeo.id) == b"png"


def test_una_cuota_yapeada_no_se_vuelve_a_yapear() -> None:
    casos = armar()
    casos.yapeos.iniciar(sesion(), DEUDA, 1)
    casos.pendientes.pop()()

    # Ni por otra asistente del mismo gerente.
    with pytest.raises(CuotaYaYapeada):
        casos.yapeos.iniciar(sesion(), DEUDA, 1)


def test_un_envio_en_duda_tampoco_se_reintenta() -> None:
    fallo = FalloCelular("ENVIO_EN_DUDA", "¿Salió?", en_duda=True)
    casos = armar(CelularFalso(fallo, fallar_en=Paso.CONSTANCIA))
    asistente = sesion()

    yapeo = casos.yapeos.iniciar(asistente, DEUDA, 1)
    casos.pendientes.pop()()

    assert yapeo.paso is Paso.FALLIDO
    assert yapeo.envio is Envio.EN_DUDA
    with pytest.raises(CuotaYaYapeada):
        casos.yapeos.iniciar(asistente, DEUDA, 1)


def test_si_fallo_antes_de_enviar_se_puede_reintentar() -> None:
    casos = armar(CelularFalso(FalloCelular("NUMERO_NO_ENCONTRADO", "No está.")))
    asistente = sesion()

    yapeo = casos.yapeos.iniciar(asistente, DEUDA, 1)
    casos.pendientes.pop()()

    assert yapeo.envio is Envio.NO
    assert yapeo.error_codigo == "NUMERO_NO_ENCONTRADO"
    casos.yapeos.iniciar(asistente, DEUDA, 1)


def test_uno_a_la_vez() -> None:
    casos = armar()
    casos.yapeos.iniciar(sesion(), DEUDA, 1)

    with pytest.raises(YapeoEnCurso):
        casos.yapeos.iniciar(sesion(), uuid4(), 1)


def test_el_yapeo_lo_ve_solo_quien_lo_empezo() -> None:
    casos = armar()
    yapeo = casos.yapeos.iniciar(sesion(), DEUDA, 1)

    with pytest.raises(YapeoNoEncontrado):
        casos.yapeos.consultar(sesion(), yapeo.id)


def test_el_gerente_no_yapea() -> None:
    casos = armar()

    with pytest.raises(SinPermiso):
        casos.yapeos.iniciar(sesion(Rol.GERENTE), DEUDA, 1)


def test_sin_la_clave_del_gerente_no_se_yapea() -> None:
    casos = armar()
    casos.billeteras.guardadas.clear()

    assert not casos.yapeos.configurado(sesion())
    with pytest.raises(YapeSinConfigurar):
        casos.yapeos.iniciar(sesion(), DEUDA, 1)


def test_con_el_registro_de_pagos_en_pausa_no_se_yapea() -> None:
    casos = armar(destinos=Destinos(bloqueado=True))

    with pytest.raises(RegistroPagosBloqueado):
        casos.yapeos.iniciar(sesion(), DEUDA, 1)
    assert casos.celular.claves == []


def test_el_gerente_registra_sus_billeteras() -> None:
    casos = armar()
    casos.billeteras.guardadas.clear()
    gerente = sesion(Rol.GERENTE)

    # Yape necesita su clave la primera vez.
    with pytest.raises(DatosBilleteraInvalidos) as error:
        casos.yapeos.guardar_billetera(gerente, {"tipo": "yape", "numero": "974 772 906"})
    assert set(error.value.campos) == {"clave"}
    casos.yapeos.guardar_billetera(
        gerente, {"tipo": "yape", "numero": "974 772 906", "clave": CLAVE}
    )
    # Cambiar el celular conserva la clave.
    casos.yapeos.guardar_billetera(gerente, {"tipo": "yape", "numero": "974772907"})
    # Plin también pide su clave; la de su banco no siempre es de 6 dígitos.
    with pytest.raises(DatosBilleteraInvalidos) as error:
        casos.yapeos.guardar_billetera(gerente, {"tipo": "plin", "numero": "912345678"})
    assert set(error.value.campos) == {"clave"}
    with pytest.raises(DatosBilleteraInvalidos):
        casos.yapeos.guardar_billetera(
            gerente, {"tipo": "plin", "numero": "912345678", "clave": "a b"}
        )
    billeteras = casos.yapeos.guardar_billetera(
        gerente, {"tipo": "plin", "numero": "912345678", "clave": "Plin2026"}
    )

    assert {(b.tipo, b.numero, b.con_clave) for b in billeteras} == {
        ("yape", "974772907", True),
        ("plin", "912345678", True),
    }
    assert casos.billeteras.clave(GERENTE_ID, "yape") == CLAVE
    assert casos.billeteras.clave(GERENTE_ID, "plin") == "Plin2026"
    with pytest.raises(DatosBilleteraInvalidos) as error:
        casos.yapeos.guardar_billetera(gerente, {"tipo": "yape", "numero": "12", "clave": "1a"})
    assert set(error.value.campos) == {"numero"}
    casos.yapeos.quitar_billetera(gerente, "plin")
    assert [b.tipo for b in casos.yapeos.billeteras(gerente)] == ["yape"]
    with pytest.raises(BilleteraNoRegistrada):
        casos.yapeos.quitar_billetera(gerente, "plin")


def test_la_asistente_no_registra_billeteras() -> None:
    casos = armar()

    with pytest.raises(SinPermiso):
        casos.yapeos.guardar_billetera(sesion(), {"tipo": "yape", "numero": "974772906"})


def test_apagado_no_esta_disponible() -> None:
    armados = armar()
    casos = Yapeos(
        None,
        Destinos(),
        armados.billeteras,
        armados.subida,  # type: ignore[arg-type]
        RevisionFalsa(),  # type: ignore[arg-type]
        armados.registro,  # type: ignore[arg-type]
        lambda: AHORA,
    )

    with pytest.raises(YapeNoDisponible):
        casos.destino(sesion(), DEUDA, None)


MIO = TitularBilletera("Johel Andree Vargas Villanueva", ("Yape", "Bcp", "Plin"))


def test_la_billetera_nueva_se_guarda_solo_si_sip_dice_que_es_del_gerente() -> None:
    sip = SipFalso({"952298729": MIO})
    casos = armar(sip=sip)
    casos.billeteras.guardadas[GERENTE_ID] = {}
    gerente = sesion(Rol.GERENTE)

    casos.yapeos.guardar_billetera(gerente, {"tipo": "yape", "numero": "952298729", "clave": CLAVE})

    # Se verifica antes de guardar; el PIN del celular es la clave de Yape que se registra.
    assert sip.consultas == [("952298729", CLAVE)]
    assert [b.numero for b in casos.yapeos.billeteras(gerente)] == ["952298729"]


@pytest.mark.parametrize(
    ("titular", "error"),
    [
        (
            TitularBilletera("Nicolas Romero Castillo", ("Yape",)),
            "no está registrado a un Yape a tu",
        ),
        (TitularBilletera(None), "no tiene ninguna billetera"),
        (TitularBilletera("Johel Andree Vargas Villanueva", ("Plin",)), "no tiene Yape"),
    ],
)
def test_una_billetera_ajena_o_inexistente_no_se_guarda(
    titular: TitularBilletera, error: str
) -> None:
    casos = armar(sip=SipFalso({"974772906": titular}))
    casos.billeteras.guardadas[GERENTE_ID] = {}

    with pytest.raises(DatosBilleteraInvalidos) as fallo:
        casos.yapeos.guardar_billetera(
            sesion(Rol.GERENTE), {"tipo": "yape", "numero": "974772906", "clave": CLAVE}
        )

    assert error in fallo.value.campos["numero"]
    # No dice a nombre de quién está: el número puede ser de otra persona.
    assert "Nicolas" not in fallo.value.campos["numero"]
    assert casos.billeteras.guardadas[GERENTE_ID] == {}


def test_si_el_celular_no_puede_verificar_no_se_guarda() -> None:
    casos = armar(sip=SipFalso(falla=True))
    casos.billeteras.guardadas[GERENTE_ID] = {}

    with pytest.raises(VerificacionFallida):
        casos.yapeos.guardar_billetera(
            sesion(Rol.GERENTE), {"tipo": "yape", "numero": "952298729", "clave": CLAVE}
        )

    assert casos.billeteras.guardadas[GERENTE_ID] == {}


def test_cambiar_solo_la_clave_no_vuelve_a_verificar() -> None:
    sip = SipFalso()
    casos = armar(sip=sip)

    casos.yapeos.guardar_billetera(
        sesion(Rol.GERENTE), {"tipo": "yape", "numero": "987654321", "clave": "123456"}
    )

    assert sip.consultas == []
    assert casos.billeteras.clave(GERENTE_ID, "yape") == "123456"


def test_el_plin_se_verifica_con_el_pin_de_yape() -> None:
    sip = SipFalso({"952298729": MIO})
    casos = armar(sip=sip)

    casos.yapeos.guardar_billetera(
        sesion(Rol.GERENTE), {"tipo": "plin", "numero": "952298729", "clave": "Clave-BBVA"}
    )

    assert sip.consultas == [("952298729", CLAVE)]


@pytest.mark.parametrize(
    ("fallo", "paso", "envio", "mensaje"),
    [
        (
            FalloCelular("CELULAR_SIN_RESPUESTA", "El celular dejó de responder por ADB."),
            Paso.BUSCANDO,
            Envio.NO,
            "El servicio de pagos no pudo completar el pago. No se envió dinero",
        ),
        (
            FalloCelular("ENVIO_EN_DUDA", "Tocamos «Yapear» y no salió.", en_duda=True),
            Paso.CONSTANCIA,
            Envio.EN_DUDA,
            "Pídele a tu gerente que revise sus movimientos antes",
        ),
        (
            FalloCelular("SALDO_INSUFICIENTE", "No hay saldo para este pago: no se envió nada."),
            Paso.IMPORTE,
            Envio.NO,
            "No hay saldo suficiente para este pago",
        ),
    ],
)
def test_quien_paga_ve_el_motivo_del_pago_y_nunca_el_celular(
    fallo: FalloCelular, paso: Paso, envio: Envio, mensaje: str
) -> None:
    casos = armar(celular=CelularFalso(fallo=fallo, fallar_en=paso))

    yapeo = casos.yapeos.iniciar(sesion(), DEUDA, 1)
    casos.pendientes.pop()()

    assert (yapeo.paso, yapeo.envio) == (Paso.FALLIDO, envio)
    assert yapeo.error_mensaje is not None and mensaje in yapeo.error_mensaje
    assert "celular" not in yapeo.error_mensaje.casefold()
    # El código técnico se conserva para los registros.
    assert yapeo.error_codigo == fallo.codigo
