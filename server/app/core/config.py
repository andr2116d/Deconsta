import base64
import binascii
import re
from typing import Literal, Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Lo que aceptan los servicios de avisos (y py_vapid) como «sub» de la firma VAPID (RFC 8292).
CONTACTO_VAPID = re.compile(r"mailto:[^@\s]+@[\w.-]+|https://(localhost|[\w-]+\.[\w.-]+)", re.I)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    entorno: Literal["desarrollo", "pruebas", "produccion"] = "desarrollo"
    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/deconsta"
    redis_url: str = "redis://localhost:6379/0"
    cors_origins: list[str] = ["http://localhost:5173"]
    timezone: str = "America/Lima"
    # Aplica las migraciones pendientes al arrancar la API.
    migrar_al_iniciar: bool = True
    nivel_registro: str = "INFO"

    # Claves de 32 bytes en base64, distintas entre sí y fuera del repositorio. Generar con:
    # python -c "import base64,secrets;print(base64.b64encode(secrets.token_bytes(32)).decode())"
    # clave_cifrado_datos cifra los datos personales (AES-256-GCM) y clave_huella_datos calcula
    # las huellas HMAC que permiten buscarlos y exigir unicidad sin descifrarlos.
    clave_cifrado_datos: SecretStr
    clave_huella_datos: SecretStr
    # Cifra los archivos de los documentos antes de subirlos al bucket (AES-256-GCM).
    clave_cifrado_archivos: SecretStr

    # Bucket privado compatible con S3: Railway Buckets en producción (estilo virtual, según su
    # pestaña Credentials) y SeaweedFS en desarrollo (estilo de ruta).
    s3_endpoint: str = "http://localhost:8333"
    s3_region: str = "us-east-1"
    s3_bucket: str = "deconsta"
    s3_access_key: SecretStr
    s3_secret_key: SecretStr
    s3_estilo_ruta: bool = True

    # Revisión de documentos con Claude. «api» usa ANTHROPIC_API_KEY (Claude Console); sin clave,
    # la revisión queda incompleta y lo que registra una asistente espera la autorización del
    # gerente. «claude_code», solo en desarrollo, usa la sesión de Claude Code de esta PC.
    ia_proveedor: Literal["api", "claude_code"] = "api"
    ia_comando_claude_code: str = "claude"
    anthropic_api_key: SecretStr | None = None
    ia_modelo: str = "claude-sonnet-5-5"
    ia_esfuerzo: Literal["low", "medium", "high", "xhigh", "max"] = "high"
    # Hilos de CPU de cada proceso del worker para PaddleOCR. Con varios procesos, conviene repartir
    # los núcleos entre ellos (núcleos / OCR_CONCURRENCIA); vacío, lo decide Paddle.
    ocr_hilos: int | None = Field(default=None, ge=1, le=64)

    # Avisos en el dispositivo (Web Push): la clave privada VAPID P-256 en base64url (32 bytes).
    # Vacía, quedan apagados y las notificaciones siguen llegando a la campana. Para generarla:
    # uv run python -m app.notificaciones.infraestructura.push
    vapid_clave_privada: SecretStr | None = None
    # Contacto que se anuncia a los servicios de avisos de los navegadores: mailto:correo o
    # https://dominio, sin ruta; con otra forma, la firma VAPID falla y no sale ningún aviso.
    vapid_contacto: str = "https://deconsta.andr2116d.online"

    # Correo saliente (el reporte mensual en PDF). Sin host, el envío por correo no está
    # disponible. En desarrollo, Mailpit: host localhost, puerto 1025, seguridad «ninguna».
    correo_smtp_host: str | None = None
    correo_smtp_puerto: int = 587
    correo_smtp_usuario: str | None = None
    correo_smtp_clave: SecretStr | None = None
    correo_smtp_seguridad: Literal["starttls", "ssl", "ninguna"] = "starttls"
    correo_remitente: str = "Deconsta <reportes@deconsta.andr2116d.online>"
    # Envíos del reporte por correo, por gerente.
    limite_envio_reportes: int = Field(default=10, ge=1)
    ventana_envio_reportes_segundos: int = Field(default=3600, ge=1)

    # Registro simple de deudas: la foto es opcional, el formulario pide lo mínimo (concepto,
    # importe, vencimiento, proveedor y categoría) y nada espera autorización del gerente: ni por
    # el titular ni por el límite de importe. Apagado (REGISTRO_SIMPLE=false) vuelve todo lo
    # anterior, que sigue en el código: lugares de pago, titular, código y la autorización.
    registro_simple: bool = True
    # Pagar con Yape (solo en local): Deconsta maneja la app de Yape del celular del gerente,
    # conectado por ADB a esta PC. Apagado, el botón no aparece. La clave de Yape la configura el
    # gerente en Deconsta. YAPE_SERIAL elige el celular si hay más de uno (adb devices).
    yape_habilitado: bool = False
    yape_adb: str = "adb"
    yape_serial: str | None = None
    # La clave de Sip (Tarjeta Oh) del celular de pagos: con Sip se verifica que la billetera que
    # registra el gerente esté a su nombre, sin mover dinero.
    sip_clave: SecretStr | None = None
    # En producción el celular no está en esta máquina: lo maneja el servicio de pagos de la Mac,
    # al que se llega por Tailscale (http://<ip de la Mac>:8765) con este token. Sin URL, Pagar
    # con Yape usa ADB en esta misma PC (solo en desarrollo).
    servicio_pagos_url: str | None = None
    servicio_pagos_token: SecretStr | None = None

    # Sin «Mantener la sesión iniciada»: plazo fijo desde el ingreso.
    sesion_duracion_minutos: int = Field(default=480, ge=5, le=1440)
    # Con «Mantener la sesión iniciada»: plazo desde el último uso; cada uso lo renueva.
    sesion_recordada_dias: int = Field(default=90, ge=1, le=365)
    cookie_sesion_nombre: str = "deconsta_sesion"
    # Solo se envía por HTTPS. Únicamente puede desactivarse en desarrollo local sobre http.
    cookie_segura: bool = True

    # Límites de frecuencia (solicitudes por ventana), compartidos entre instancias vía Redis.
    limite_ingreso_por_origen: int = Field(default=20, ge=1)
    ventana_ingreso_por_origen_segundos: int = Field(default=60, ge=1)
    limite_ingreso_por_usuario: int = Field(default=10, ge=1)
    ventana_ingreso_por_usuario_segundos: int = Field(default=900, ge=1)
    limite_cambio_contrasena: int = Field(default=5, ge=1)
    ventana_cambio_contrasena_segundos: int = Field(default=900, ge=1)
    limite_desbloqueo: int = Field(default=20, ge=1)
    ventana_desbloqueo_segundos: int = Field(default=3600, ge=1)
    # Actualizaciones de «Mi cuenta» (datos y usuario), que pueden pedir la contraseña actual.
    limite_actualizacion_cuenta: int = Field(default=10, ge=1)
    ventana_actualizacion_cuenta_segundos: int = Field(default=900, ge=1)
    # Altas, bloqueos, eliminaciones y recuperaciones de asistentes de un mismo gerente.
    limite_gestion_equipo: int = Field(default=30, ge=1)
    ventana_gestion_equipo_segundos: int = Field(default=3600, ge=1)
    # Altas, ediciones, archivos y reactivaciones de categorías de un mismo gerente.
    # Altas, ediciones y archivos de proveedores, por gerente.
    limite_gestion_proveedores: int = Field(default=60, ge=1)
    ventana_gestion_proveedores_segundos: int = Field(default=3600, ge=1)
    # Registrar, revelar o quitar la tarjeta de pagos, por gerente; cada intento de contraseña
    # cuenta.
    limite_tarjeta: int = Field(default=10, ge=1)
    ventana_tarjeta_segundos: int = Field(default=3600, ge=1)
    limite_gestion_categorias: int = Field(default=60, ge=1)
    ventana_gestion_categorias_segundos: int = Field(default=3600, ge=1)
    # Cambios del límite y de los titulares autorizados, y pruebas de las reglas, por gerente.
    limite_gestion_reglas: int = Field(default=60, ge=1)
    ventana_gestion_reglas_segundos: int = Field(default=3600, ge=1)
    # Documentos que sube una misma cuenta.
    limite_subida_documentos: int = Field(default=30, ge=1)
    ventana_subida_documentos_segundos: int = Field(default=3600, ge=1)
    # Registros y decisiones sobre deudas de una misma cuenta.
    limite_gestion_deudas: int = Field(default=120, ge=1)
    ventana_gestion_deudas_segundos: int = Field(default=3600, ge=1)
    # Subir comprobantes y registrar pagos: un pago por partes sube varios vouchers.
    limite_gestion_pagos: int = Field(default=120, ge=1)
    ventana_gestion_pagos_segundos: int = Field(default=3600, ge=1)

    @field_validator(
        "ocr_hilos",
        "correo_smtp_host",
        "correo_smtp_usuario",
        "yape_serial",
        "sip_clave",
        "servicio_pagos_url",
        "servicio_pagos_token",
        mode="before",
    )
    @classmethod
    def vacio_es_none(cls, valor: object) -> object:
        # OCR_HILOS= (vacío, como en .env.example) significa «sin fijar», no un entero inválido.
        if isinstance(valor, str) and not valor.strip():
            return None
        return valor

    @field_validator("clave_cifrado_datos", "clave_huella_datos", "clave_cifrado_archivos")
    @classmethod
    def validar_clave(cls, valor: SecretStr) -> SecretStr:
        try:
            crudo = base64.b64decode(valor.get_secret_value(), validate=True)
        except (binascii.Error, ValueError) as error:
            raise ValueError("debe estar codificada en base64") from error
        if len(crudo) != 32:
            raise ValueError("debe tener 32 bytes")
        return valor

    @field_validator("vapid_contacto")
    @classmethod
    def validar_contacto_vapid(cls, valor: str) -> str:
        if not CONTACTO_VAPID.fullmatch(valor):
            raise ValueError("debe ser mailto:correo o https://dominio, sin ruta")
        return valor

    @model_validator(mode="after")
    def validar_seguridad(self) -> Self:
        claves = {
            self.clave_cifrado_datos.get_secret_value(),
            self.clave_huella_datos.get_secret_value(),
            self.clave_cifrado_archivos.get_secret_value(),
        }
        if len(claves) < 3:
            raise ValueError(
                "clave_cifrado_datos, clave_huella_datos y clave_cifrado_archivos deben ser "
                "distintas"
            )
        if self.entorno == "produccion" and not self.cookie_segura:
            raise ValueError("En producción la cookie de sesión debe ser segura (HTTPS)")
        if self.entorno == "produccion" and self.ia_proveedor != "api":
            raise ValueError("En producción la revisión con IA solo usa la API de Anthropic")
        if self.yape_habilitado and self.servicio_pagos_url and not self.servicio_pagos_token:
            raise ValueError("SERVICIO_PAGOS_URL necesita SERVICIO_PAGOS_TOKEN")
        if self.entorno == "produccion" and self.yape_habilitado and not self.servicio_pagos_url:
            # ADB nunca corre en el servidor: en producción el celular lo maneja la Mac.
            raise ValueError("En producción Pagar con Yape necesita SERVICIO_PAGOS_URL")
        return self

    @property
    def clave_cifrado(self) -> bytes:
        return base64.b64decode(self.clave_cifrado_datos.get_secret_value())

    @property
    def clave_huella(self) -> bytes:
        return base64.b64decode(self.clave_huella_datos.get_secret_value())

    @property
    def clave_archivos(self) -> bytes:
        return base64.b64decode(self.clave_cifrado_archivos.get_secret_value())


# Las claves llegan del entorno o del .env; mypy no puede saberlo.
settings = Settings()  # type: ignore[call-arg]
