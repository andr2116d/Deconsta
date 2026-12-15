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
