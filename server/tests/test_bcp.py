"""Transferencias a terceros BCP contra un BCP simulado, sin ADB: reproduce lo aprendido en el
celular. Al abrir, el aviso de las opciones de desarrollador; el ingreso es una vista web con la
clave y «Continuar»; «Realizar transferencia» envía sin otra confirmación; la constancia se
descarga con el diálogo de Android en Descargas."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from xml.sax.saxutils import quoteattr

import pytest

from app.yape.dominio.errores import FalloCelular
from app.yape.dominio.modelos import Constancia, Paso
from app.yape.infraestructura.bcp import CelularBcp

CLAVE = "654321"
PIN = "211602"
CUENTA = "19312345678055"
ORIGEN = "19107654329091"
TITULARES = ("Útiles La Pizarra S.A.C.", "Útiles La Pizarra")
BCP = "com.bcp.bank.bcp"
ID = f"{BCP}:id/"
BIOMETRIA = "com.samsung.android.biometrics.app.setting"
DOCUMENTOS = "com.google.android.documentsui"
JPG = b"\xff\xd8\xff\xe0constancia"


@dataclass
class N:
    texto: str = ""
    descripcion: str = ""
    recurso: str = ""
    clase: str = "TextView"
    habilitado: bool = True
    limites: tuple[int, int, int, int] = (0, 0, 0, 0)
    al_tocar: Callable[[], None] | None = None
    paquete: str = BCP


@dataclass
class BcpFalso:
    clave_correcta: bool = True
    titular: str = "UTILES LA PIZARRA SAC"
    cuenta_existe: bool = True
    saldo: Decimal = Decimal("50")
    # Lo que pasa al tocar «Realizar transferencia»: exito, token, nada.
    al_transferir: str = "exito"
    descarga: bool = True
    calificacion: bool = True
    origen: str = ORIGEN
    pantalla: str = "escritorio"
    clave: str = ""
    cuenta: str = ""
    monto: str = ""
    intentos_clave: int = 0
    enviado: bool = False
    archivos: dict[str, bytes] = field(default_factory=dict)
    tocados: list[str] = field(default_factory=list)
    cerrado: bool = False
    continuo: bool = False
    token_avanza: bool = True

    def ir(self, pantalla: str) -> Callable[[], None]:
        def ir() -> None:
            self.pantalla = pantalla

        return ir

    def nodos(self) -> list[N]:
        p = self.pantalla
        if p == "desarrollador":
            return [
                N("Desactiva las opciones de desarrollador"),
                N(
                    "Omitir",
                    recurso=f"{ID}developerModeRetryBCPButtonRectangle",
                    clase="Button",
                    limites=(45, 2000, 1035, 2150),
                    al_tocar=self.ir("previa"),
                ),
            ]
        if p == "previa":
            return [
                N("Hola, Johel"),
                N(
                    "Ingresar Clave de internet",
                    clase="Button",
                    limites=(45, 1800, 1035, 1950),
                    al_tocar=self.ir("ingreso"),
                ),
            ]
        if p == "ingreso":
            return [
                N("Ingresa tu Clave de internet"),
                N("•" * len(self.clave), clase="EditText", limites=(90, 600, 990, 700)),
                N(
                    "",
                    "Continuar",
                    clase="Button",
                    habilitado=len(self.clave) == 6,
                    limites=(45, 900, 1035, 1050),
                    al_tocar=self._entrar,
                ),
            ]
        if p == "clave_errada":
            return [N("Clave de internet incorrecta. Te quedan 2 intentos."), N("Entendido")]
        if p == "inicio":
            nodos = [
                N("", "Cuenta Ahorro Soles 570-03860591-0-40 S/ 50.00", clase="Button"),
                N(
                    "",
                    "Transferir dinero",
                    clase="Button",
                    limites=(45, 1200, 300, 1400),
                    al_tocar=self.ir("transferir"),
                ),
                N("", "Yapear a celular", clase="Button", limites=(320, 1200, 600, 1400)),
            ]
            if self.calificacion:
                nodos += [
                    N("¿Te gusta la app?", paquete="com.android.vending"),
                    N(
                        "Ahora no",
                        clase="Button",
                        limites=(100, 1600, 500, 1700),
                        al_tocar=self._sin_calificacion,
                        paquete="com.android.vending",
                    ),
                ]
            return nodos
        if p == "transferir":
            # Como en el celular: la etiqueta partida en dos líneas, en la descripción del grupo
            # y en el texto de debajo.
            return [
                N("Transferir dinero", "Transferir dinero"),
                N("Elige un tipo de transferencia"),
                N("", "Entre mis\ncuentas BCP", clase="ViewGroup", limites=(45, 450, 281, 697)),
                N(
                    "",
                    "A terceros\nBCP",
                    clase="ViewGroup",
                    limites=(292, 450, 528, 697),
                    al_tocar=self.ir("cuenta"),
                ),
                N("A terceros\nBCP", limites=(292, 609, 528, 697)),
                N("", "A otros\nbancos", clase="ViewGroup", limites=(540, 450, 776, 697)),
            ]
        if p == "cuenta":
            nodos = [
                N("Nueva transferencia", "Nueva transferencia"),
                N(
                    self._formateada(),
                    recurso=f"{ID}transferThirdPartyInputNumberBCPInput",
                    clase="EditText",
                    limites=(68, 362, 1012, 508),
                ),
                N(
                    recurso=f"{ID}transferThirdPartyInputContinueBCPButton",
                    clase="FrameLayout",
                    limites=(189, 1980, 892, 2115),
                    al_tocar=self._continuar,
                ),
                N("Continuar", recurso=f"{ID}textView", habilitado=len(self.cuenta) == 14),
            ]
            if self.continuo:
                nodos.append(N("La cuenta no existe. Verifica el número."))
            return nodos
        if p == "monto":
            # Como en el celular (2026-12-15): la cabecera con el titular y la tarjeta «Desde».
            nodos = [
                N("Transferir a tercero BCP", "Transferir a tercero BCP"),
                N(
                    "",
                    f"{self.titular}, Número de cuenta Termina en 8055, Moneda Soles",
                    f"{ID}subAccountHeader",
                    "ViewGroup",
                    limites=(243, 326, 838, 628),
                ),
                N("RO", recurso=f"{ID}avatarLetterView"),
                N(self.titular, recurso=f"{ID}titleTextView", limites=(311, 453, 770, 554)),
                N("**** 8055 - Moneda Soles", recurso=f"{ID}txt_subtitle_1"),
                N("Moneda y monto"),
                N("S/ ", recurso=f"{ID}BCPAtmCurrencyTextView"),
                N(
                    f"{Decimal(self.monto or 0) / 100:.2f}",
                    recurso=f"{ID}BCPAtmAmountEditText",
                    clase="EditText",
                    limites=(206, 1189, 438, 1330),
                ),
                N("Desde"),
                N(
                    "",
                    f"Cuenta Digital Soles, {self.saldo} Soles, Número de cuenta que termina en 909"
                    "",
                    f"{ID}layoutAccountSelectionSourceBCPCardAccount",
                    "CardView",
                    limites=(68, 1555, 1012, 1760),
                ),
                N(
                    "Cuenta Digital Soles",
                    recurso=f"{ID}titleTextView",
                    limites=(119, 1609, 771, 1657),
                ),
                N(
                    f"**** {self.origen[-4:]}",
                    recurso=f"{ID}subTitleTextView",
                    limites=(119, 1663, 771, 1706),
                ),
                N(
                    f"S/ {self.saldo}",
                    recurso=f"{ID}amountTextView",
                    limites=(816, 1638, 961, 1677),
                ),
                N(
                    "",
                    "Realizar transferencia",
                    f"{ID}bcpButton",
                    "FrameLayout",
                    habilitado=bool(self.monto),
                    limites=(189, 2125, 892, 2205),
                    al_tocar=self._transferir,
                ),
                N("Realizar transferencia", recurso=f"{ID}textView", habilitado=bool(self.monto)),
            ]
            if self.monto and Decimal(self.monto) / 100 > self.saldo:
                nodos.append(N("Saldo insuficiente"))
            return nodos
        if p == "token":
            # El Token Digital se valida solo: se avanza con «Siguiente».
            return [
                N("Confirma la operación con tu Token Digital"),
                N(
                    "Siguiente",
                    clase="Button",
                    habilitado=self.token_avanza,
                    limites=(45, 2000, 1035, 2150),
                    al_tocar=self._confirmar_token,
                ),
            ]
        if p == "exito":
            return [
                N(
                    "¡Transferencia exitosa!",
                    recurso=f"{ID}transferThirdPartySummaryReceiverTitleTextView",
                ),
                N(f"S/ {Decimal(self.monto) / 100:.2f}"),
                N(self.titular),
                N("Número de operación"),
                N("02354845", recurso=f"{ID}firstFieldRightOLLabelAmount"),
                N(
                    "Descargar",
                    recurso=f"{ID}fltDownloadButton",
                    clase="Button",
                    limites=(45, 2000, 500, 2150),
                    al_tocar=self._descargar,
                ),
            ]
        if p == "guardar":
            return [
                N(
                    "voucher_20261215-101500.jpg",
                    recurso="android:id/title",
                    clase="EditText",
                    paquete=DOCUMENTOS,
                ),
                N(
                    "GUARDAR",
                    recurso="android:id/button1",
                    clase="Button",
                    limites=(700, 2100, 1000, 2200),
                    al_tocar=self._guardar,
                    paquete=DOCUMENTOS,
                ),
            ]
        if p == "huella":
            return [
                N("Confirma tu dato biométrico", paquete=BIOMETRIA),
                N(
                    "Cancelar",
                    recurso=f"{BIOMETRIA}:id/button_negative",
                    clase="Button",
                    limites=(390, 1769, 690, 1870),
                    al_tocar=self.ir("desarrollador"),
                    paquete=BIOMETRIA,
                ),
            ]
        return []

    def _formateada(self) -> str:
        c = self.cuenta
        return f"{c[:3]}-{c[3:11]}-{c[11:12]}-{c[12:]}" if len(c) == 14 else c

    def _entrar(self) -> None:
        self.intentos_clave += 1
        self.pantalla = "inicio" if self.clave_correcta else "clave_errada"

    def _sin_calificacion(self) -> None:
        self.calificacion = False

    def _continuar(self) -> None:
        self.continuo = not self.cuenta_existe
        if self.cuenta_existe:
            self.pantalla = "monto"

    def _transferir(self) -> None:
        if self.al_transferir == "exito":
            self.enviado = True
            self.pantalla = "exito"
        elif self.al_transferir == "token":
            self.pantalla = "token"
        else:
            self.enviado = True

    def _confirmar_token(self) -> None:
        self.enviado = True
        self.pantalla = "exito"

    def _descargar(self) -> None:
        if self.descarga:
            self.pantalla = "guardar"

    def _guardar(self) -> None:
        self.archivos["/sdcard/Download/voucher_20261215-101500.jpg"] = JPG
        self.pantalla = "exito"

    def xml(self) -> str:
        nodos = "".join(
            f"<node text={quoteattr(n.texto)} content-desc={quoteattr(n.descripcion)}"
            f' resource-id="{n.recurso}" class="android.widget.{n.clase}" package="{n.paquete}"'
            f' enabled="{str(n.habilitado).lower()}"'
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
        if a[:2] == ["exec-out", "screencap"]:
            return b"\x89PNGcaptura"
        if a[:2] == ["exec-out", "cat"]:
            if a[2] not in self.archivos:
                raise OSError("No such file")
            return self.archivos[a[2]]
        assert a[0] == "shell"
        if a[1:3] == ["input", "tap"]:
            x, y = int(a[3]), int(a[4])
            # Lo de encima (la calificación) va al final del árbol: se toca primero.
            for n in reversed(self.nodos()):
                x1, y1, x2, y2 = n.limites
                if x1 <= x <= x2 and y1 <= y <= y2 and n.al_tocar:
                    self.tocados.append(n.texto or n.descripcion)
                    n.al_tocar()
                    break
        elif a[1:3] == ["input", "text"]:
            texto = a[3].strip("'").replace("%s", " ")
            if self.pantalla == "ingreso":
                self.clave = texto
            elif self.pantalla == "cuenta":
                self.cuenta = texto
            elif self.pantalla == "monto":
                self.monto = texto
        elif a[1] == "rm":
            self.archivos.pop(a[3], None)
        elif a[1] == "ls":
            return "\n".join(r.rsplit("/", 1)[-1] for r in self.archivos).encode()
        elif a[1:3] == ["dumpsys", "power"]:
            return b"mWakefulness=Awake"
        elif a[1:3] == ["dumpsys", "window"]:
            return b"isKeyguardShowing=false"
        elif a[1:3] == ["dumpsys", "input_method"]:
            return b"mInputShown=false"
        elif a[1] == "monkey":
            self.pantalla = "huella"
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


def transferir(
    bcp: BcpFalso, simulacro: bool = False, titulares: tuple[str, ...] = TITULARES
) -> tuple[Constancia, list[Paso]]:
    tiempo = Tiempo()
    celular = CelularBcp(ejecutor=bcp, pausa=tiempo.pausa, reloj=tiempo.reloj, simulacro=simulacro)
    pasos: list[Paso] = []
    constancia = celular.transferir(
        CUENTA, Decimal("1.00"), titulares, ORIGEN, CLAVE, PIN, pasos.append
    )
    return constancia, pasos


def fallo(bcp: BcpFalso, **opciones: object) -> FalloCelular:
    with pytest.raises(FalloCelular) as error:
        transferir(bcp, **opciones)  # type: ignore[arg-type]
    return error.value


def test_transfiere_de_principio_a_fin_y_trae_la_constancia_del_bcp() -> None:
    bcp = BcpFalso()

    constancia, pasos = transferir(bcp)

    assert bcp.enviado
    # La cuenta tal cual; el monto en céntimos, como en un cajero.
    assert (bcp.clave, bcp.cuenta, bcp.monto) == (CLAVE, CUENTA, "100")
    assert pasos == [
        Paso.ABRIENDO,
        Paso.DESBLOQUEANDO,
        Paso.BUSCANDO,
        Paso.IMPORTE,
        Paso.ENVIANDO,
        Paso.CONSTANCIA,
    ]
    assert (constancia.imagen, constancia.formato) == (JPG, "jpg")
    assert (constancia.operacion, constancia.destinatario) == ("02354845", "UTILES LA PIZARRA SAC")
    assert constancia.importe == Decimal("1")
    # La constancia no queda en el celular.
    assert bcp.archivos == {}


def test_quita_el_aviso_de_desarrollador_y_la_calificacion() -> None:
    bcp = BcpFalso()

    transferir(bcp)

    assert "Omitir" in bcp.tocados
    assert "Ahora no" in bcp.tocados


def test_el_simulacro_se_detiene_antes_de_realizar_la_transferencia() -> None:
    bcp = BcpFalso()

    error = fallo(bcp, simulacro=True)

    assert error.codigo == "SIMULACRO"
    assert bcp.monto == "100"
    assert not bcp.enviado
    assert "Realizar transferencia" not in bcp.tocados


def test_la_clave_se_escribe_una_sola_vez() -> None:
    bcp = BcpFalso(clave_correcta=False)

    error = fallo(bcp)

    assert error.codigo == "CLAVE_RECHAZADA"
    assert "incorrecta" in error.mensaje
    assert bcp.intentos_clave == 1


def test_no_transfiere_a_una_cuenta_de_otro_titular() -> None:
    bcp = BcpFalso(titular="QUISPE MAMANI JUAN")

    error = fallo(bcp)

    assert error.codigo == "TITULAR_NO_COINCIDE"
    assert "QUISPE MAMANI JUAN" in error.mensaje
    assert not bcp.enviado
    assert not error.en_duda


def test_una_cuenta_que_no_existe_no_sigue() -> None:
    bcp = BcpFalso(cuenta_existe=False)

    error = fallo(bcp)

    assert error.codigo == "CUENTA_DESTINO_INVALIDA"
    assert "no existe" in error.mensaje
    assert not bcp.enviado


def test_sin_saldo_no_transfiere() -> None:
    bcp = BcpFalso(saldo=Decimal("0.50"))

    error = fallo(bcp)

    assert error.codigo == "SALDO_INSUFICIENTE"
    assert "0.50" in error.mensaje
    assert not error.en_duda
    assert not bcp.enviado
    assert bcp.monto == ""


def test_no_transfiere_desde_otra_cuenta_del_gerente() -> None:
    bcp = BcpFalso(origen="19107654321234")

    error = fallo(bcp)

    assert error.codigo == "ORIGEN_NO_COINCIDE"
    assert "1234" in error.mensaje
    assert not bcp.enviado


def test_si_algo_falla_antes_de_enviar_cierra_el_bcp() -> None:
    bcp = BcpFalso(titular="QUISPE MAMANI JUAN")

    fallo(bcp)

    assert bcp.cerrado


def test_si_pide_el_token_avanza_con_siguiente_hasta_la_constancia() -> None:
    bcp = BcpFalso(al_transferir="token")

    constancia, _ = transferir(bcp)

    assert bcp.enviado
    assert bcp.tocados.count("Siguiente") == 1
    assert constancia.operacion == "02354845"


def test_si_el_token_no_deja_avanzar_no_se_envia() -> None:
    bcp = BcpFalso(al_transferir="token", token_avanza=False)

    error = fallo(bcp)

    assert error.codigo == "TOKEN_SIN_AVANZAR"
    assert not error.en_duda
    assert not bcp.enviado
    assert bcp.cerrado


def test_sin_transferencia_exitosa_el_envio_queda_en_duda() -> None:
    bcp = BcpFalso(al_transferir="nada")

    error = fallo(bcp)

    assert error.codigo == "ENVIO_EN_DUDA"
    assert error.en_duda


def test_si_no_se_puede_descargar_la_constancia_se_captura_la_pantalla() -> None:
    bcp = BcpFalso(descarga=False)

    constancia, _ = transferir(bcp)

    assert (constancia.formato, constancia.operacion) == ("png", "02354845")
    assert constancia.imagen.startswith(b"\x89PNG")
