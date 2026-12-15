"""Errores de los yapeos. Cada uno trae un código estable para el frontend y un mensaje que dice qué
ocurrió y qué hacer."""

from collections.abc import Mapping


class ErrorYape(Exception):
    codigo = "ERROR_YAPE"
    mensaje = "No pudimos completar el yapeo."

    def __init__(self, mensaje: str | None = None, campos: Mapping[str, str] | None = None) -> None:
        self.mensaje = mensaje or self.mensaje
        self.campos = dict(campos or {})
        super().__init__(self.mensaje)


class YapeNoDisponible(ErrorYape):
    codigo = "YAPE_NO_DISPONIBLE"
    mensaje = "El servicio de pagos no está disponible en este momento."


class YapeSinConfigurar(ErrorYape):
    codigo = "YAPE_SIN_CONFIGURAR"
    mensaje = "Tu gerente aún no registró su Yape con su clave en su billetera digital."


class DatosBilleteraInvalidos(ErrorYape):
    codigo = "DATOS_INVALIDOS"
    mensaje = "Revisa los datos marcados."


class BilleteraNoRegistrada(ErrorYape):
    codigo = "BILLETERA_NO_REGISTRADA"
    mensaje = "No tienes registrada esa billetera."


class RegistroPagosBloqueado(ErrorYape):
    codigo = "REGISTRO_PAGOS_BLOQUEADO"
    mensaje = (
        "Tu registro de pagos está en pausa: no se yapea un pago que no podrías registrar. Tu "
        "gerente puede permitirte registrar pagos otra vez."
    )


class YapeoSinPago(ErrorYape):
    codigo = "YAPEO_SIN_PAGO"
    mensaje = "Este yapeo no terminó con una constancia: no se puede registrar su pago."


class SinDestinoYape(ErrorYape):
    codigo = "SIN_DESTINO_YAPE"
    mensaje = (
        "Esta deuda no la cobra un proveedor registrado con Yape, Plin o una cuenta del BCP en "
        "soles."
    )


class CuentaPropia(ErrorYape):
    codigo = "CUENTA_PROPIA"
    mensaje = (
        "La cuenta del proveedor es la misma cuenta del BCP de tu gerente: no se transfiere a sí "
        "misma. Revisa la cuenta registrada del proveedor."
    )


class YapeoNoEncontrado(ErrorYape):
    codigo = "YAPEO_NO_ENCONTRADO"
    mensaje = "No encontramos ese yapeo."


class YapeoEnCurso(ErrorYape):
    codigo = "YAPEO_EN_CURSO"
    mensaje = "Estamos procesando otro pago. Espera a que termine e inténtalo otra vez."


class CuotaYaYapeada(ErrorYape):
    codigo = "CUOTA_YA_YAPEADA"
    mensaje = (
        "Esta cuota ya se yapeó desde Deconsta, o su envío quedó en duda. Revisa tus movimientos "
        "en Yape antes de volver a pagarla."
    )


class FalloCelular(ErrorYape):
    """El celular no hizo lo esperado. `envio` dice si el dinero llegó a salir."""

    codigo = "FALLO_CELULAR"

    def __init__(self, codigo: str, mensaje: str, *, en_duda: bool = False) -> None:
        self.codigo = codigo
        self.en_duda = en_duda
        super().__init__(mensaje)


class VerificacionFallida(ErrorYape):
    codigo = "VERIFICACION_FALLIDA"
    mensaje = (
        "No pudimos verificar que la billetera esté a tu nombre: no se guardó. Vuelve a "
        "intentarlo en un momento."
    )


# Las fallas que se le explican a quien paga tal como las dijo el banco: tienen que ver con el pago
# (saldo, titular, límites, la clave del gerente) y no con cómo se hace. El resto (el servicio no
# abrió una app, no leyó una pantalla…) se explica con un mensaje general del servicio de pagos.
MOTIVOS_VISIBLES = frozenset(
    {
        "SALDO_INSUFICIENTE",
        "LIMITE_EXCEDIDO",
        "SUPERA_LIMITE_YAPE",
        "CLAVE_RECHAZADA",
        "TITULAR_NO_COINCIDE",
        "CUENTA_DESTINO_INVALIDA",
        "ORIGEN_NO_COINCIDE",
        "NUMERO_NO_ENCONTRADO",
        "NUMERO_SIN_YAPE",
        "SIN_ENTIDAD_DESTINO",
        "PLIN_CON_COMISION",
    }
)
