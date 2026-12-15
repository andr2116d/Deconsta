"""Errores de los proveedores y de la tarjeta de pagos, con un código estable y un mensaje que
dice qué corregir. Ninguno incluye números de cuenta ni de tarjeta."""

from collections.abc import Mapping


class ErrorProveedores(Exception):
    codigo = "ERROR_PROVEEDORES"
    mensaje = "No pudimos completar la operación."

    def __init__(self, mensaje: str | None = None, campos: Mapping[str, str] | None = None) -> None:
        self.mensaje = mensaje or self.mensaje
        self.campos = dict(campos or {})
        super().__init__(self.mensaje)


class DatosProveedorInvalidos(ErrorProveedores):
    codigo = "DATOS_INVALIDOS"
    mensaje = "Revisa los datos marcados."


class ProveedorNoEncontrado(ErrorProveedores):
    codigo = "PROVEEDOR_NO_ENCONTRADO"
    mensaje = "No encontramos ese proveedor en tu espacio."


class ProveedorDuplicado(ErrorProveedores):
    codigo = "PROVEEDOR_DUPLICADO"
    mensaje = "Ya registraste un proveedor con ese RUC."


class LimiteProveedores(ErrorProveedores):
    codigo = "LIMITE_PROVEEDORES"

    def __init__(self, maximo: int) -> None:
        super().__init__(f"Puedes tener hasta {maximo} proveedores activos.")


class DatosTarjetaInvalidos(ErrorProveedores):
    codigo = "DATOS_INVALIDOS"
    mensaje = "Revisa los datos de la tarjeta."


class TarjetaAjena(ErrorProveedores):
    """No está entre las tarjetas del gerente, o sus datos no coinciden: no se dice cuál."""

    codigo = "TARJETA_AJENA"
    mensaje = "Esta tarjeta no está a tu nombre. Revisa los datos."

    def __init__(self) -> None:
        super().__init__(campos={"numero": "Esta tarjeta no está a tu nombre."})


class VerificacionTarjetaFallida(ErrorProveedores):
    codigo = "VERIFICACION_FALLIDA"
    mensaje = (
        "El servicio no pudo verificar que la tarjeta esté a tu nombre. No se guardó: inténtalo "
        "otra vez en unos minutos."
    )


class CuentaAjena(ErrorProveedores):
    """No está entre las cuentas del gerente en su banca, o la banca no es suya."""

    codigo = "CUENTA_AJENA"
    mensaje = "Esta cuenta no está a tu nombre. Revisa el número."

    def __init__(self) -> None:
        super().__init__(campos={"numero": "Esta cuenta no está a tu nombre."})


class VerificacionCuentaFallida(ErrorProveedores):
    codigo = "VERIFICACION_FALLIDA"
    mensaje = (
        "El servicio no pudo verificar que la cuenta esté a tu nombre. No se guardó: inténtalo "
        "otra vez en unos minutos."
    )


class TarjetaNoRegistrada(ErrorProveedores):
    codigo = "TARJETA_NO_REGISTRADA"
    mensaje = "Todavía no registraste una tarjeta para pagar a tus proveedores."


class DatosCuentaInvalidos(ErrorProveedores):
    codigo = "DATOS_INVALIDOS"
    mensaje = "Revisa los datos de la cuenta."


class CuentaPagoNoRegistrada(ErrorProveedores):
    codigo = "CUENTA_PAGO_NO_REGISTRADA"
    mensaje = "Todavía no registraste tu cuenta bancaria."


class ContrasenaIncorrecta(ErrorProveedores):
    codigo = "CONTRASENA_INCORRECTA"
    mensaje = "La contraseña no es correcta."
