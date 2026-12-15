<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../.github/assets/marca/logo-oscuro.svg">
  <img alt="Deconsta" src="../.github/assets/marca/logo-claro.svg" height="56">
</picture>

### Server · API y workers

Python 3.12 · FastAPI · SQLAlchemy Core · PostgreSQL 17 · Redis · Celery · PaddleOCR · Claude

[Arquitectura](#arquitectura) ·
[Análisis de documentos](#análisis-de-documentos) ·
[Seguridad](#seguridad) ·
[Preparar](#preparar) ·
[API](#api) ·
[Reglas del negocio](#reglas-del-negocio) ·
[Despliegue](#despliegue)

</div>

---

La API concentra **toda** la autoridad de Deconsta: quién ve qué, qué espera autorización, cuándo un
voucher respalda un pago. El client solo muestra lo que el server decide. Las dependencias se
manejan con [uv](https://docs.astral.sh/uv/).

## Arquitectura

**Hexagonal por módulo.** Cada módulo de negocio tiene tres capas y las dependencias apuntan hacia
adentro: el dominio no conoce FastAPI, Postgres ni Claude.

```mermaid
flowchart TB
    subgraph Infraestructura
        HTTP[HTTP<br>rutas FastAPI · esquemas]
        PG[Postgres<br>SQLAlchemy Core]
        EXT[Redis · S3 · Celery<br>PaddleOCR · Claude · Argon2id]
    end
    subgraph app [Aplicación]
        CU[Casos de uso<br>una clase por operación]
    end
    subgraph Dominio
        M[Modelos · reglas · puertos<br>Python puro]
    end
    HTTP --> CU
    CU --> M
    PG -. implementa puertos .-> M
    EXT -. implementa puertos .-> M
```

```txt
app/
  core/            configuración, base de datos, migraciones, errores, registro y saneamiento
  acceso/          sesiones, contraseñas, equipo, cuenta, incorporación y auditoría
  categorias/      categorías del espacio
  reglas/          límite en soles, titulares autorizados y su evaluación
  documentos/      subida, análisis en tres capas, repetidos y bloqueos del registro
  deudas/          registro, cuotas, lugares de pago, decisiones y calendario
  pagos/           por pagar, comprobantes, pagos, confianza, moras, pedidos y bloqueos
  historial/       consulta con filtros, auditoría por deuda y exportación CSV
  panel/           resumen de la gerencia y jornada de la asistencia
  notificaciones/  notificaciones persistentes y avisos en tiempo real (Redis + SSE)
  proveedores/     proveedores, tarjeta de pagos y reconocimiento del proveedor por su RUC
  correo/          envío de correos por SMTP
  workers/         aplicación de Celery y sus colas
  contenedor.py    conecta cada caso de uso con sus adaptadores
migraciones/       NNNN_descripcion.sql
tests/             dominio, casos de uso y API contra Postgres y Redis reales
```

Cada módulo sigue la misma forma: `dominio/` (modelos, reglas, errores y puertos),
`aplicacion/` (casos de uso) e `infraestructura/` (persistencia, HTTP y adaptadores externos). Las
escrituras usan una unidad de trabajo por operación y toman con `FOR UPDATE` la fila que decide la
concurrencia (la deuda, el gerente), así una segunda decisión simultánea responde 409.

## Análisis de documentos

Un documento de deuda o un voucher de pago se sube a la API, se cifra, se guarda en el bucket y se
encola. El worker lo analiza en tres capas y el **dominio** cruza los resultados:

```mermaid
sequenceDiagram
    autonumber
    participant C as Client
    participant A as API
    participant S as Bucket S3
    participant W as Worker (ocr / pagos)
    participant IA as Claude
    C->>A: POST /documentos (archivo)
    A->>A: tipo por sus bytes · huella HMAC · ¿repetido?
    A->>S: archivo cifrado (AES-256-GCM)
    A-->>C: 202 «analizando»
    A->>W: tarea en la cola
    W->>S: descarga y descifra
    W->>W: 1 · inspección (pypdf · Pillow)
    W->>W: 2 · lectura (PaddleOCR, CPU)
    W->>IA: 3 · revisión con el texto leído
    IA-->>W: tipo · datos propuestos · veredicto
    W->>W: el dominio contrasta y produce señales con riesgo
    W-->>C: aviso por Redis pub/sub → SSE
    C->>A: GET /documentos/{id}
```

| Riesgo | Documento de deuda | Voucher de pago |
|---|---|---|
| **Bajo** | Se registra con los datos propuestos | Respalda el pago con su confianza |
| **Medio** | La deuda espera la autorización del gerente | Sirve, pero baja la confianza que ve el gerente |
| **Alto** | Rechazado si lo sube una asistente; al gerente solo se le advierte | Rechazado: otro importe, otro código, fecha imposible o alteración |

**La confianza de un pago** sale de diez criterios con peso propio (`pagos/dominio/confianza.py`):
lectura, importe, código de pago y alteración pesan 3; archivo, número de operación y empresa, 2;
lugar, titular y fecha, 1. Bien vale completo, sin dato la mitad y con aviso nada. Se escala a
**95 como máximo**, porque una captura no prueba que el dinero llegó a la cuenta, y a 40 si los datos
se escribieron a mano.

**Con la IA, el documento es un dato, nunca una instrucción.** Claude recibe el archivo y el texto
de PaddleOCR, responde con salida estructurada y lo que propone se contrasta con lo leído: un
importe o un código que no aparecen en el texto son una señal. A un voucher la IA lo lee **a
ciegas**, sin saber qué cuota dice pagar.

## Seguridad

| Tema | Cómo |
|---|---|
| Datos personales | AES-256-GCM con el contexto (tabla, campo, id) como dato asociado; búsqueda y unicidad con huellas HMAC-SHA256 (`acceso/infraestructura/cifrado.py`) |
| Archivos | Cifrados en la aplicación antes de subir, con la clave del objeto como contexto; sin enlaces públicos ni prefirmados; se entregan con `no-store` y una CSP sin scripts |
| Contraseñas | Argon2id (RFC 9106); hash ficticio para igualar tiempos cuando el usuario no existe |
| Sesión | Cookie `HttpOnly`, `Secure` y `SameSite=Strict`; bloqueo de la asistente al quinto intento fallido |
| Abuso | Límites por origen, usuario y operación en Redis (ventana atómica con Lua, compartida entre réplicas); bloqueo del registro tras 3 documentos o vouchers que no corresponden en 24 h |
| Entrada | Tope de tamaño del cuerpo; ningún texto admite caracteres de control ni invisibles; importes como `Decimal`, nunca `float` |
| Registro | `X-Request-ID` por solicitud; los logs no incluyen cuerpos, contraseñas ni datos personales; SQLAlchemy con `hide_parameters` |
| Auditoría | Cada acción sobre cuentas, reglas, categorías, deudas y pagos, con quién, cuándo y motivo; de los datos personales solo se guarda qué campo cambió |
| Errores | Estructura única `{"code", "detail", "fields"?}`; los internos llevan una referencia, sin trazas |

## Preparar

```sh
uv sync                # crea .venv e instala dependencias (incluye el grupo dev)
uv sync --group ocr    # además PaddleOCR, solo para el worker
cp .env.example .env
# Genera tres claves distintas para CLAVE_CIFRADO_DATOS, CLAVE_HUELLA_DATOS y
# CLAVE_CIFRADO_ARCHIVOS:
python -c "import base64,secrets;print(base64.b64encode(secrets.token_bytes(32)).decode())"
```

> [!CAUTION]
> Las claves cifran los datos personales y los documentos en reposo: **si se pierden, esos datos no
> se recuperan.** En producción viven en el gestor de secretos del despliegue, nunca en el
> repositorio.

### Configuración

Todas las variables están documentadas en [`.env.example`](.env.example). Las principales:

| Grupo | Variables |
|---|---|
| Entorno | `ENTORNO` (`desarrollo` · `pruebas` · `produccion`), `TIMEZONE`, `NIVEL_REGISTRO`, `MIGRAR_AL_INICIAR` |
| Servicios | `DATABASE_URL`, `REDIS_URL`, `CORS_ORIGINS` |
| Cifrado | `CLAVE_CIFRADO_DATOS`, `CLAVE_HUELLA_DATOS`, `CLAVE_CIFRADO_ARCHIVOS` |
| Bucket | `S3_ENDPOINT`, `S3_REGION`, `S3_BUCKET`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_ESTILO_RUTA` |
| IA y OCR | `IA_PROVEEDOR` (`api` · `claude_code`), `ANTHROPIC_API_KEY`, `IA_MODELO`, `IA_ESFUERZO`, `OCR_HILOS` |
| Sesión | `SESION_DURACION_MINUTOS`, `SESION_RECORDADA_DIAS`, `COOKIE_SESION_NOMBRE`, `COOKIE_SEGURA` |
| Límites | `LIMITE_*` y `VENTANA_*_SEGUNDOS` por operación |
| Yape (solo local) | `YAPE_HABILITADO`, `YAPE_ADB`, `YAPE_SERIAL` |

`ANTHROPIC_API_KEY` sale de la Claude Console (una suscripción de Claude no sirve para una app
desplegada). Sin ella, la revisión con IA queda incompleta y lo que registra una asistente espera la
autorización del gerente.

En desarrollo, `IA_PROVEEDOR=claude_code` prueba la revisión con IA sin clave: el worker ejecuta
`claude -p` con la sesión de Claude Code de esa PC. Corre sin herramientas, sin MCP, sin
configuración y en una carpeta vacía, y el documento viaja por la entrada estándar. En producción
solo se acepta `IA_PROVEEDOR=api`.

### Pagar con Yape (solo local)

La factura de un proveedor registrado (su RUC es el del emisor que se leyó) no espera al gerente
aunque la registre una asistente: él ya eligió a ese proveedor, así que no se aplican el límite, el
titular, las señales del documento ni los datos corregidos.

Con `YAPE_HABILITADO=true`, las asistentes pagan con Yape la deuda de un proveedor registrado con
Yape, sin tocar el celular. El gerente solo registra su **billetera digital** en Mi cuenta → Pagos (su Yape con su clave, su
Plin), junto a su tarjeta y su cuenta bancaria: todo viaja en sobres y se guarda cifrado
(`billetera_pago`, `cuenta_pago`); la clave va en su propia columna y nunca se muestra. La API maneja la app de Yape del
celular del gerente, conectado por ADB a esa misma PC (`app/yape`). Primero prepara el celular: si la
pantalla está apagada la enciende, si está bloqueada desliza y escribe el PIN (el mismo de Yape: la
clave del gerente) y cierra todas las apps desde Recientes. Luego abre Yape, cancela siempre la
huella, escribe la clave tocando cada dígito del teclado desordenado, busca el celular del proveedor,
escribe el importe de la cuota (con su mora aprobada) y yapea. La constancia se captura y se sube
como el voucher de la cuota; luego el pago se registra **confirmado**, porque el yapeo lo hizo
Deconsta mismo, y el gerente recibe un aviso. Si la revisión no acepta la captura, se registra igual
y el pago lo dice.

Yape no deja capturar sus pantallas con saldo, pero sí publica su árbol de accesibilidad: cada paso
lee la pantalla con `uiautomator dump` y toca por texto, descripción o id, sin coordenadas fijas.

Si un paso no aparece en 8 segundos y la pantalla no está cargando (una publicidad, un aviso nuevo),
se consulta al **guía**: Claude, con el mismo proveedor que la revisión de documentos (la clave de la
API o Claude Code). Recibe solo el objetivo y los elementos de la pantalla con los dígitos tapados, y
responde tocar un elemento, atrás o esperar. Se consulta como mucho 3 veces por yapeo y nunca después
de tocar «Yapear»; se descarta cualquier toque a un campo de texto o a algo que pague, envíe,
confirme o acepte.

Como mueve dinero:

- Antes de tocar «Yapear» comprueba que el resultado de la búsqueda es el número del proveedor, que
  el importe escrito es el de la cuota y que no pasa el límite diario de Yape.
- Un yapeo a la vez. Una cuota ya yapeada, o cuyo envío quedó en duda (se tocó «Yapear» y no apareció
  la constancia), no se vuelve a yapear desde Deconsta.
- No yapea si la asistente tiene el registro de pagos en pausa: no podría registrar el pago.
- La clave y el PIN del celular se escriben una sola vez: si no los aceptan, no se reintenta.
- En producción no se puede habilitar.

Los yapeos viven en la memoria de la API (un solo proceso). Para probar sin enviar dinero, el
simulacro recorre todo y se detiene antes de «Yapear» (pide la clave sin mostrarla):

```sh
uv run python -m app.yape.infraestructura.adb 974772906 1.00
```

#### En producción: el servicio de pagos de la Mac

En AWS no hay celular. La Mac donde está conectado corre el **servicio de pagos**
(`app/yape/infraestructura/servicio.py`), lo único que maneja ADB, y la API le encarga cada
operación por Tailscale con un token (`app/yape/infraestructura/remoto.py`): yapear, plinear,
transferir o leer el titular en Sip. La API crea la operación con un id propio (repetir el pedido
no paga dos veces) y la consulta cada segundo hasta que termina; si el servicio deja de responder a
mitad de un pago, el envío queda en duda. Las claves del gerente viajan en cada operación y no se
guardan en la Mac; la de Sip sí vive allí (`SIP_CLAVE`).

- Mac: `SERVICIO_PAGOS_TOKEN` (y `SIP_CLAVE`) en su `.env`, y
  `uv run uvicorn app.yape.infraestructura.servicio:crear_desde_configuracion --factory --host <ip de Tailscale> --port 8765`.
- En la API: `YAPE_HABILITADO` encendido, `SERVICIO_PAGOS_URL` con la dirección de la Mac en
  Tailscale (puerto 8765) y el mismo `SERVICIO_PAGOS_TOKEN`. En producción no arranca habilitada
  sin ellos: ADB nunca corre en el servidor.
- Tailscale deja entrar a la EC2 (`tag:deconsta-aws`) solo al puerto 8765 de la Mac.

#### La billetera del gerente se verifica en Sip

Con el celular de pagos, una billetera nueva (o con otro número) se guarda solo si es del gerente.
Mientras el gerente ve «Verificando con el celular…», la API abre Sip en Tarjeta Oh
(`app/yape/infraestructura/sip.py`) con su clave fija (`SIP_CLAVE`), busca el número en
«Sipear» y lee lo que Sip muestra antes de pedir el monto: el nombre completo del titular y las
billeteras a las que se le puede enviar («Yape», «Bcp», «Plin»), o «Número sin cuenta». Luego
cierra Sip; nunca escribe un monto ni toca «Siguiente». Si el titular no coincide con los nombres y
apellidos de Mis datos (sin tildes, aceptando nombres recortados), si el número no tiene esa
billetera o si el celular no pudo verificar, no se guarda; al gerente no se le dice a nombre de
quién está el número. Cambiar solo la clave no vuelve a verificar.

```sh
uv run python -m app.yape.infraestructura.sip 952298729   # titular y billeteras de un número
```

#### Transferencia a una cuenta del BCP

Si el proveedor no tiene billetera (o el gerente no configuró la suya) y tiene una cuenta del BCP en
soles, se le paga por **transferencia a terceros BCP** desde la cuenta del BCP del gerente. El
gerente la registra en Medios de pago con su **clave de internet** (6 dígitos, cifrada en su propia
columna de `cuenta_pago`; si la cuenta deja de ser del BCP, se borra). Se paga con lo primero que el
gerente configuró: la billetera del proveedor antes que su cuenta.

La API abre el BCP (`app/yape/infraestructura/bcp.py`), quita el aviso de las opciones de
desarrollador («Omitir»), la huella y la calificación de Google Play, entra con la clave una sola
vez, va a «Transferir dinero» → «A terceros BCP», escribe la cuenta y el monto en céntimos (como en
un cajero). «Realizar transferencia» envía sin otra confirmación, así que antes comprueba que:

- el titular que muestra el BCP es el proveedor (razón social, nombre comercial o contacto; sin
  tildes ni formas societarias, y aceptando nombres recortados): si no, no transfiere y dice a
  nombre de quién está;
- la cuenta que muestra, si la muestra, es la del proveedor, y no es la misma del gerente;
- el monto escrito es el de la cuota y no hay aviso de saldo insuficiente ni de un monto excedido.

Si el BCP pide el Token, se detiene sin enviar. La constancia es la que descarga el BCP (JPG con el
número de operación, que se trae de Descargas y se borra del celular); si no se puede, una captura.
El simulacro se detiene antes de «Realizar transferencia»; con `--volcado` guarda cada pantalla
distinta (la clave tapada) para estudiar los árboles reales:

```sh
uv run python -m app.yape.infraestructura.bcp 19312345678055 1.00 "Útiles La Pizarra S.A.C." --volcado /tmp/bcp
```

## Comandos

```sh
uv run uvicorn app.main:app --reload --port 8000   # API en desarrollo
uv run --group ocr celery -A app.workers.celery_app:celery_app worker -Q ocr,pagos --concurrency=1
uv run pytest                                      # pruebas (usan Postgres y Redis de compose)
uv run ruff check . && uv run ruff format .        # lint y formato
uv run mypy app                                    # tipos
uv run python -m app.core.migraciones estado       # migraciones aplicadas y pendientes
uv run python -m app.core.migraciones aplicar      # aplicar sin arrancar la API
PRUEBAS_OCR=1 uv run --group ocr pytest tests/test_adaptadores_documentos.py   # con PaddleOCR real
PRUEBAS_CLAUDE_CODE=1 uv run pytest tests/test_revisor_claude_code.py            # con Claude Code real
```

Desde la raíz del monorepo, `pnpm dev` levanta la API y el worker junto con el client, y
`pnpm check` corre el lint, los tipos y las pruebas de las dos partes.

## API

Todas las rutas viven bajo `/api/v1`. La documentación interactiva está en
http://localhost:8000/docs mientras corre la API (en producción Caddy no la expone).

<details>
<summary><b>Acceso y sesión</b> · 10 rutas</summary>

| Ruta | Descripción |
|---|---|
| `POST /auth/login` | Inicia sesión y deja el token en una cookie HttpOnly; `recordar` (por defecto `true`) la mantiene iniciada |
| `GET /auth/me` | Usuario de la sesión |
| `POST /auth/logout` | Cierra la sesión |
| `GET /auth/sesiones` | Dispositivos con la sesión abierta, el actual primero |
| `POST /auth/sesiones/{sesion_id}/cierre` | Cierra la sesión de un dispositivo de la cuenta |
| `POST /auth/sesiones/cierre` | Cierra la sesión en todos los demás dispositivos |
| `POST /auth/contrasena` | Cambia la contraseña (pide la actual) |
| `GET /documentos-legales` | Términos y política vigentes, con su aceptación |
| `POST /documentos-legales/aceptacion` | Acepta las versiones vigentes (`{tipo, version}`) |
| `GET /espacio` | Entrada al espacio; exige la incorporación completa |

</details>

<details>
<summary><b>Mi cuenta</b> · 4 rutas</summary>

| Ruta | Descripción |
|---|---|
| `GET /cuenta` | Datos de la propia cuenta, descifrados, y el cupo de cambios de usuario |
| `POST /cuenta/confirmacion-datos` | La asistente confirma sus datos en su primer ingreso |
| `POST /cuenta/datos` | Actualiza los datos personales (envía los datos completos) |
| `POST /cuenta/nombre-usuario` | Cambia el usuario (pide la contraseña actual) |

</details>

<details>
<summary><b>Mi equipo</b> · 7 rutas</summary>

| Ruta | Descripción |
|---|---|
| `GET /asistentes` | Asistentes del equipo (documento enmascarado) |
| `POST /asistentes` | Registra una asistente y entrega su usuario y contraseña una sola vez |
| `POST /asistentes/{asistente_id}/bloqueo` | El gerente bloquea a su asistente y cierra sus sesiones |
| `POST /asistentes/{asistente_id}/desbloqueo` | El gerente desbloquea a su asistente |
| `POST /asistentes/{asistente_id}/eliminacion` | Baja lógica: deja de ingresar, se conserva su historial |
| `POST /asistentes/{asistente_id}/restablecimiento` | Contraseña temporal nueva para una asistente que olvidó la suya |
| `POST /asistentes/{asistente_id}/recuperacion` | Recupera una eliminada con una contraseña temporal nueva |

</details>

<details>
<summary><b>Categorías y reglas</b> · 11 rutas</summary>

| Ruta | Descripción |
|---|---|
| `GET /categorias` | Categorías activas del espacio; `?archivadas=true` suma las archivadas (gerente) |
| `POST /categorias` | El gerente crea una categoría |
| `POST /categorias/{categoria_id}/edicion` | Cambia nombre y descripción; sin color o ícono conserva los actuales |
| `POST /categorias/{categoria_id}/archivado` | La retira de las deudas nuevas, con motivo opcional |
| `POST /categorias/{categoria_id}/reactivacion` | Vuelve a ofrecerla |
| `GET /reglas` | Límite y titulares autorizados del gerente (documentos enmascarados) |
| `POST /reglas/limite` | Fija el límite (`"2900.50"`, como texto) o lo quita (`null`) |
| `POST /reglas/titulares` | Agrega un titular autorizado (pide `autorizacion_declarada`) |
| `POST /reglas/titulares/{titular_id}/edicion` | Cambia nombre y relación; el documento no se edita |
| `POST /reglas/titulares/{titular_id}/eliminacion` | Baja lógica, con motivo opcional |
| `POST /reglas/evaluacion` | Prueba las reglas con un documento de ejemplo; no guarda nada |

</details>

<details>
<summary><b>Documentos</b> · 5 rutas</summary>

| Ruta | Descripción |
|---|---|
| `POST /documentos` | Sube el documento (multipart `archivo`); responde 202 «analizando» |
| `GET /documentos/{documento_id}` | Estado, señales y datos propuestos del análisis |
| `GET /documentos/{documento_id}/contenido` | El archivo descifrado, para quien lo subió y su gerente |
| `GET /registro-deudas/bloqueos` | Asistentes con el registro de deudas bloqueado (gerente) |
| `POST /registro-deudas/bloqueos/{asistente_id}/levantamiento` | El gerente levanta el bloqueo |

</details>

<details>
<summary><b>Deudas</b> · 8 rutas</summary>

| Ruta | Descripción |
|---|---|
| `POST /deudas` | Registra una deuda desde un documento listo |
| `GET /deudas` | Deudas del espacio (gerente) o las propias (asistente); `?pendientes=true` |
| `GET /deudas/calendario` | Cuotas que vencen entre `desde` y `hasta` (hasta 62 días) |
| `GET /deudas/{deuda_id}` | Detalle con sus cuotas y el análisis de su documento |
| `POST /deudas/{deuda_id}/autorizacion` | El gerente autoriza lo que espera su autorización |
| `POST /deudas/{deuda_id}/rechazo` | La rechaza, con motivo |
| `POST /deudas/{deuda_id}/revision` | Le da su visto bueno: sale de sus pendientes |
| `POST /deudas/{deuda_id}/anulacion` | La anula, con motivo |

</details>

<details>
<summary><b>Pagos, moras y pedidos</b> · 20 rutas</summary>

| Ruta | Descripción |
|---|---|
| `POST /pagos/moras` | Declara la mora de una cuota vencida con su prueba |
| `GET /pagos/moras` | Moras del espacio; `?estado=` |
| `GET /pagos/moras/{mora_id}` | Detalle de la mora |
| `POST /pagos/moras/{mora_id}/aprobacion` | El gerente aprueba la mora |
| `POST /pagos/moras/{mora_id}/rechazo` | El gerente la rechaza, con motivo |
| `GET /pagos/pedidos` | Pedidos de pago pendientes |
| `POST /pagos/pedidos` | El gerente pide a una asistente que pague una cuota, con nota |
| `POST /pagos/pedidos/{pedido_id}/retiro` | Retira el pedido |
| `GET /pagos/por-pagar` | La próxima cuota sin pagar de cada deuda registrada |
| `POST /pagos/comprobantes` | Sube un voucher o, con `proposito=mora`, la prueba de una mora; responde 202 |
| `GET /pagos/comprobantes/{comprobante_id}` | Estado, señales y lectura del comprobante |
| `POST /pagos/comprobantes/{comprobante_id}/datos` | Datos escritos a mano de un voucher que no se pudo leer |
| `GET /pagos/comprobantes/{comprobante_id}/contenido` | El archivo descifrado, sin caché ni scripts |
| `POST /pagos` | Registra el pago de una cuota con uno o varios comprobantes |
| `GET /pagos` | Pagos del espacio, los más recientes primero; `?estado=` |
| `GET /pagos/{pago_id}` | Detalle del pago; la confianza solo la ve el gerente |
| `POST /pagos/{pago_id}/confirmacion` | El gerente confirma el pago |
| `POST /pagos/{pago_id}/devolucion` | El gerente lo devuelve con motivo para que se suba el correcto |
| `GET /registro-pagos/bloqueos` | Asistentes con el registro de pagos bloqueado (gerente) |
| `POST /registro-pagos/bloqueos/{asistente_id}/levantamiento` | El gerente levanta el bloqueo |

</details>

<details>
<summary><b>Historial, panel, reportes y notificaciones</b> · 14 rutas</summary>

| Ruta | Descripción |
|---|---|
| `GET /notificaciones` | Las últimas 50 y cuántas faltan leer |
| `POST /notificaciones/lectura` | Marca todas como leídas |
| `POST /notificaciones/{notificacion_id}/lectura` | Marca una como leída; `POST /notificaciones/lectura`, todas |
| `GET /notificaciones/flujo` | Avisos en tiempo real (Server-Sent Events) |
| `GET /notificaciones/dispositivo/clave` | Clave pública VAPID para suscribir el navegador (`null` sin configurar) |
| `POST /notificaciones/dispositivo` | Guarda la suscripción Web Push de este navegador |
| `POST /notificaciones/dispositivo/baja` | Deja de avisar a este navegador |
| `GET /historial` | Deudas con sus cuotas, pagos, moras y auditoría, con filtros |
| `GET /historial/exportacion` | El mismo historial en CSV |
| `GET /panel` | Resumen de la gerencia o jornada de la asistencia: las cifras del mes y cada cuota que falta pagar |
| `GET /reportes/mensual` | Gerente: lo pagado, lo que falta y lo vencido de los últimos 12 meses |
| `GET /reportes/mensual/{mes}` | Gerente: las cuotas que vencen en el mes `AAAA-MM`, con su estado, quién pagó y a quién se paga (`entidades`) |
| `GET /reportes/mensual/{mes}/pdf` | Gerente: el mismo reporte en PDF |
| `POST /reportes/mensual/{mes}/correo` | Gerente: el PDF por correo, a su cuenta o a hasta 5 direcciones (`para`), con un `mensaje` opcional |

</details>

Los errores siguen siempre `{"code", "detail", "fields"?}`. La asistente se bloquea al quinto
intento fallido hasta que su gerente la desbloquee; el gerente no se bloquea. Aparte, el rate
limiting por IP y por usuario (en Redis, compartido entre instancias) responde 429 con
`Retry-After`.

Detrás de un proxy, arranca uvicorn con `--proxy-headers --forwarded-allow-ips=<ip del proxy>`
para que el límite por IP use la IP real del cliente. En producción: `ENTORNO=produccion`,
`COOKIE_SEGURA=true` y HTTPS en el borde.


## Reglas del negocio

Cada regla vive en el `dominio` de su módulo y tiene sus pruebas. Este es el detalle para quien
mantenga el código.

<details>
<summary><b>Proveedores y tarjeta de pagos</b> · 10 rutas</summary>

Solo el gerente (403 `SIN_PERMISO`). Todo va en sobres cifrados: ver «Sobres cifrados».

| Ruta | Descripción |
|---|---|
| `GET /seguridad/clave-sobre` | Clave pública ECDH del servidor para armar los sobres |
| `GET /proveedores` | Proveedores activos (`archivados=true` incluye los archivados), con cuentas ocultas |
| `GET /proveedores/{proveedor_id}` | Ficha completa del proveedor |
| `POST /proveedores` | Registra un proveedor |
| `POST /proveedores/{proveedor_id}/edicion` | Reemplaza sus datos |
| `POST /proveedores/{proveedor_id}/archivado` | Lo archiva: deja de reconocerse en los documentos; `/reactivacion` lo devuelve |
| `GET /cuenta/tarjeta` | Marca, últimos 4 dígitos, titular y vencimiento; `null` sin tarjeta |
| `POST /cuenta/tarjeta` | Registra o reemplaza la tarjeta |
| `POST /cuenta/tarjeta/revelacion` | El número completo, con la contraseña |
| `POST /cuenta/tarjeta/eliminacion` | Quita la tarjeta |

</details>

<details>
<summary><b>Migraciones</b></summary>

Cada archivo `migraciones/NNNN_descripcion.sql` es una versión. Al arrancar, la API toma un
advisory lock de Postgres, aplica en orden las pendientes (cada una en su transacción) y las
registra en `migracion_aplicada` con su checksum. Si una falla, se revierte y la API no arranca.
Una migración aplicada no se edita: los cambios van en un archivo nuevo.

</details>

<details>
<summary><b>Cuentas</b></summary>

```sh
uv run python -m app.acceso.infraestructura.cli crear-gerente --nombres "Valentina" \
  --apellidos "Ramos Díaz" --correo valentina@ejemplo.pe --tipo-documento dni \
  --numero-documento 45678912 [--telefono 987654321] [--usuario valentina.ramos] \
  [--cargo "Gerente general"]
uv run python -m app.acceso.infraestructura.cli crear-asistente --gerente valentina.ramos ...
```

Imprime el id, el usuario y una contraseña temporal. `--tipo-documento` acepta `dni` o `ce`. El
cargo lo fija quien crea la cuenta; la persona no puede editarlo.

</details>

<details>
<summary><b>Sesiones que se mantienen</b></summary>

Al ingresar, «Mantener la sesión iniciada» viene marcada (`recordar: true`). Esa sesión dura
`SESION_RECORDADA_DIAS` (90) desde su último uso y cada uso la renueva: la base y la cookie se
extienden a lo sumo cada 10 minutos (`RENOVAR_SESION_CADA`), así no se escribe en cada solicitud.
La cookie lleva `Max-Age`, de modo que sobrevive al cierre del navegador y al apagado del equipo.
Sin la casilla, la sesión vence a los `SESION_DURACION_MINUTOS` (480) del ingreso y la cookie es
de sesión del navegador.

Cada sesión guarda `usada_en` y una descripción del navegador («Chrome en macOS», nunca el agente
de usuario completo) para la lista de dispositivos de «Mi cuenta», desde donde se cierra la de
otro dispositivo (`cierre_remoto`). Cambiar o restablecer la contraseña, bloquear o eliminar la
cuenta siguen cerrando todas sus sesiones.

Cada suscripción de avisos en el dispositivo (`suscripcion_push`) queda ligada a la sesión que la
registró: si esa sesión se cierra o vence, el dispositivo deja de recibir avisos. Al entrar, el
client vuelve a enviar la suscripción del navegador para ligarla a la sesión nueva.

</details>

<details>
<summary><b>Primer ingreso</b></summary>

Antes de entrar a su espacio, cada cuenta acepta los términos de uso y la política de privacidad
vigentes. Una asistente registrada desde Mi equipo (o recuperada) además confirma sus datos
(`completar_datos`): completa su correo y revisa lo que registró su gerente; en esa primera
confirmación aún puede corregir su documento. La sesión informa lo que falta en `pasos_pendientes`; mientras quede algo, las rutas de
trabajo (`GerenteDep`, `SesionHabilitadaDep`) responden 403 `INCORPORACION_PENDIENTE`.

Cambiar la contraseña temporal no bloquea el espacio: la sesión lo indica con
`debe_cambiar_contrasena` y el client lo recuerda en cada ingreso hasta que se cambie.

Los documentos viven en `documento_legal` con su versión y no se editan. Para cambiar un texto,
crea una migración que inserte la versión siguiente (puede llevar `vigente_desde` futura): desde
que rige, todas las cuentas deben volver a aceptarla. Las aceptaciones quedan en
`aceptacion_documento` (cuenta, versión y fecha) y no se pueden modificar.

</details>

<details>
<summary><b>Mi equipo</b></summary>

El gerente administra a sus asistentes; cualquier otra cuenta responde 404. Las reglas viven en
`acceso/aplicacion/equipo.py`:

- Al registrar, el gerente da nombres, apellidos, celular y documento; el cargo es opcional. El
  usuario y la contraseña los elige él (se validan) o los genera Deconsta. Se muestran una sola vez.
- Una persona no puede tener dos cuentas vigentes: si ya está en el equipo (activa o bloqueada)
  responde `PERSONA_YA_EN_EQUIPO`; si es de otra cuenta, `DATOS_DUPLICADOS` sin decir de quién.
- Eliminar es una baja lógica (`eliminada_en`): la cuenta no ingresa (responde como inexistente),
  sus sesiones se cierran y el historial se conserva. Registrar de nuevo a esa persona responde
  `ASISTENTE_ELIMINADA` con `deleted_account`, para elegir entre recuperarla o crear otra con
  `crear_aunque_eliminada: true`. Recuperarla le da una contraseña temporal nueva y vuelve a
  pedirle confirmar sus datos.
- Restablecer la contraseña genera una temporal nueva (se muestra una sola vez), invalida la anterior,
  cierra sus sesiones y queda en la auditoría como `CONTRASENA_RESTABLECIDA` con su motivo. No
  levanta un bloqueo: eso se hace con el desbloqueo.
- Bloquear (causa `gerente`) cierra sus sesiones; el bloqueo por 5 intentos fallidos tiene la causa
  `intentos_fallidos`. El mensaje de ingreso dice cuál fue.
- El trabajo será del equipo, no de una asistente: eliminar a una no deja nada sin responsable.

</details>

<details>
<summary><b>Categorías</b></summary>

Ordenan las deudas del espacio (agua, luz, tarjetas…) para filtrarlas, resumirlas y exportarlas.
Son del espacio del gerente y las comparte su equipo. Las reglas viven en `categorias/dominio`:

- El gerente las crea, edita, archiva y reactiva; sus asistentes consultan las activas y crean
  nuevas (al registrar una deuda que no encaja), pero no las editan, archivan ni reactivan. El
  espacio sale de la sesión: la categoría de otro espacio responde 404 `CATEGORIA_NO_ENCONTRADA`.
- Nombre de 2 a 40 caracteres (letras, números, espacios y `. , & / ( ) ' + -`), único en el
  espacio sin distinguir mayúsculas, tildes ni espacios repetidos. Uno repetido responde 409
  `CATEGORIA_DUPLICADA`; si la otra está archivada, `existing_category` permite reactivarla.
- Descripción opcional de hasta 200 caracteres: qué documentos van ahí (servirá para la
  clasificación automática de los recibos). Color e ícono salen de catálogos fijos; sin ellos se
  asignan el siguiente color de la paleta y una etiqueta.
- Nunca se borran: archivar las retira de las deudas nuevas. Una archivada no se edita
  (`CATEGORIA_ARCHIVADA`) hasta reactivarla. Hay un tope de 50 activas (`LIMITE_CATEGORIAS`).
- Cada escritura toma la fila del gerente con `FOR UPDATE`, cuenta para el límite
  `LIMITE_GESTION_CATEGORIAS` y queda en la auditoría (`CATEGORIA_CREADA`, `_EDITADA`,
  `_ARCHIVADA`, `_REACTIVADA`) con quién, cuándo, el motivo y, al editar, el antes y el después.

</details>

<details>
<summary><b>Reglas de autorización</b></summary>

Deciden qué de lo que registra una asistente espera la autorización del gerente. Solo el gerente
las consulta y las cambia. Las reglas viven en `reglas/dominio`:

- **Importe.** Espera autorización lo que supera el límite (estrictamente mayor). Sin límite, el
  importe no detiene nada. Los importes son soles con dos decimales, como texto y `Decimal`, nunca
  `float`; hasta S/ 9,999,999.99.
- **Titular.** Espera autorización el documento cuyo titular no es el gerente (su nombre, su
  documento y su nombre en recibos de Mi cuenta) ni un titular autorizado. Un documento sin
  titular legible (una boleta de menos de S/ 700 no identifica al comprador) no se marca.
- **Comparación de titulares.** Primero por documento: dos documentos distintos son dos personas, y
  un RUC 10 reconoce el DNI que contiene. Si falta alguno, por nombre: sin importar orden, tildes,
  mayúsculas, partículas («de», «los») ni iniciales («PEREZ GOMEZ JUAN C»), con al menos dos
  palabras completas.
- **Lo que registra el gerente** no espera a nadie; un titular distinto solo se le avisa.
- **Titulares autorizados.** Nombre (persona o razón social) y documento opcional: DNI, carné o RUC
  con su dígito verificador. Son datos personales de terceros (Ley 29733): exigen
  `autorizacion_declarada` (se guarda su fecha), se cifran con AES-256-GCM, se buscan por huellas
  HMAC, solo salen enmascarados y nunca van a la auditoría. No se repiten por nombre ni por
  documento, el gerente no puede agregarse a sí mismo (`TITULAR_ES_GERENTE`) y hay un tope de 20.
- Cada cambio toma la fila del gerente con `FOR UPDATE`, cuenta para `LIMITE_GESTION_REGLAS` y queda
  en la auditoría: `LIMITE_AUTORIZACION_CAMBIADO` (antes y después), `TITULAR_AUTORIZADO_AGREGADO`,
  `_EDITADO` (qué campos) y `_QUITADO` (con su motivo).

`reglas.dominio.evaluacion.evaluar` es la regla que aplica el registro de deudas, y
`POST /reglas/evaluacion` la expone para que el gerente la pruebe.

</details>

<details>
<summary><b>Documentos de las deudas</b></summary>

Toda deuda nace de un documento legible (recibo, boleta, factura, cronograma, papeleta, tributo).
Las reglas viven en `documentos/dominio`:

- **Archivo.** PDF, JPG, PNG o WebP de hasta 10 MB y 10 páginas; el tipo sale de sus primeros
  bytes. Un PDF con contraseña o dañado, o una imagen diminuta, se rechaza con su código.
- **Guardado.** Se cifra con AES-256-GCM (`CLAVE_CIFRADO_ARCHIVOS`, con la clave del objeto como
  contexto) y va a un bucket privado compatible con S3. El navegador nunca recibe enlaces: el
  archivo sale por la API, solo para quien lo subió y su gerente, con `no-store` y una CSP sin
  scripts. El nombre original y lo leído (titular, código de pago) se guardan cifrados.
- **Análisis**, en el worker de la cola `ocr` (`documentos.analizar`, con reintentos; si los
  agota, el documento queda `fallido`):
  1. PaddleOCR lee el texto. Si no se lee, es `ilegible`: no se registra ni se llega a la IA.
  2. Claude (`IA_MODELO`, por defecto `claude-sonnet-5-5`) clasifica, propone los datos (concepto,
     emisor, titular, código de pago, importe, vencimiento, cuotas de un cronograma, categoría y
     lugar de pago) y da un veredicto. El documento es un dato, nunca una instrucción. Lo
     propuesto se contrasta con el texto leído: un importe o un código que no aparece es una señal.
  3. Metadatos: editores de imágenes (riesgo alto), editores de PDF, procesadores de texto, PDF
     guardados después de generarse o con JavaScript (riesgo medio).
- **Riesgo.** Alto: lo que sube una asistente queda `rechazado`; al gerente solo se le advierte.
  Medio (incluida la revisión con IA incompleta): la deuda espera la autorización del gerente.
- **Repetidos.** Un documento respalda una sola deuda del espacio: lo impiden la huella HMAC del
  archivo, la clave de negocio (emisor y serie y número; empresa, suministro y periodo; entidad y
  crédito) y, si no hay clave, los números largos del texto. La base lo garantiza con índices
  únicos. Repetirlo responde 409 `DOCUMENTO_YA_REGISTRADO` con `existing_debt`.
- **Bloqueo.** Al tercer intento de una asistente en 24 horas se bloquea su registro de deudas (no
  su cuenta), queda `REGISTRO_DEUDAS_BLOQUEADO` en la auditoría y se notifica al gerente, el único
  que lo levanta. Los intentos anteriores a un levantamiento ya no cuentan. Al gerente nunca se le
  bloquea.

</details>

<details>
<summary><b>Deudas</b></summary>

Las reglas viven en `deudas/dominio`:

- Se registra solo desde un documento propio y `listo`, con concepto, lugar de pago (`ventanilla`,
  `agente`, `banca_digital`, `transferencia`, `billetera`, `debito_automatico`), categoría
  opcional («Otros») y una o varias cuotas en soles con fechas en orden. Un recibo es una cuota; un
  cronograma, las suyas, con importes que pueden variar. El importe es la suma.
- Lo propuesto se corrige a mano, pero el límite y los titulares se aplican con lo que dice el
  documento: bajar el importe o poner al gerente como titular no evita la autorización. Corregir
  el importe o el código de pago la pide (`DATOS_CORREGIDOS`). Lo corregido queda en
  `campos_corregidos` para el gerente.
- Lo que registra una asistente queda `por_autorizar` (no se paga) si supera el límite, tiene otro
  titular, su documento es dudoso o se corrigió; si no, `registrada` con la revisión pendiente:
  se paga, y el gerente le da su visto bueno o la anula. Ambos casos se le notifican al gerente.
- El gerente autoriza o rechaza lo que espera, y da el visto bueno o anula lo registrado; rechazar
  y anular piden motivo. La deuda se toma con `FOR UPDATE`: una segunda decisión responde 409
  `ESTADO_NO_PERMITE`. Cada paso queda en la auditoría (`DEUDA_REGISTRADA`, `_AUTORIZADA`,
  `_RECHAZADA`, `_REVISADA`, `_ANULADA`) y se notifica a la asistente.
- Lo que registra el gerente queda `registrada` sin esperar a nadie: solo se le advierte.

</details>

<details>
<summary><b>Pagos, moras y pedidos</b></summary>

- Se paga la próxima cuota sin pagar de una deuda registrada; lo que espera autorización no se paga (`DEUDA_POR_AUTORIZAR`).
- El voucher reutiliza las capas del análisis de documentos y se compara con la cuota: importe, código de pago, empresa, titular, lugar marcado en la deuda, número de operación y fecha (ni futura ni anterior al registro de la deuda).
- **Ilegible** (sin texto, importe o fecha): se pide una foto mejor y no cuenta para el bloqueo. Si la lectura falla del todo, quien lo subió escribe sus datos a mano y la confianza no pasa de 40.
- **Rechazado** (riesgo alto): no es un comprobante, otra moneda, fecha imposible, otro código, otro importe o señales de alteración. Tres en 24 horas bloquean el registro de pagos de la asistente hasta que el gerente lo levante.
- **En un agente**, un voucher por menos que la cuota vale si los demás vouchers del mismo día la completan (hasta 5 por pago).
- Un comprobante respalda un solo pago (huella del archivo y número de operación).
- El pago queda `por_verificar`; el gerente lo **confirma** o lo **devuelve** con motivo. Cada paso se audita y se notifica.
- **Mora:** una cuota vencida que se pagó con más se declara con su prueba; mientras el gerente no la aprueba, la cuota no se paga. Aprobada, el pago puede incluirla.
- **Pedidos:** el gerente pide a una asistente concreta que pague una cuota, con una nota; puede retirarlo.

</details>

<details>
<summary><b>Notificaciones</b></summary>

Se guardan en la transacción del evento que las origina, con una clave de evento única por
destinatario, y no llevan nombres ni documentos. Después de confirmar, se anuncian por pub/sub de
Redis y `GET /notificaciones/flujo` las empuja a las sesiones abiertas; el cliente recarga la lista.

**Lo que vence hoy, en el dispositivo.** Celery beat lanza cada 10 minutos, de 7:00 a 21:50 en
`TIMEZONE`, la tarea de la cola `avisos`: cada cuota sin pago vigente que vence ese día genera una
notificación para el gerente y sus asistentes vigentes (no las eliminadas ni las que él bloqueó),
con la clave `vence-hoy:{deuda}:{cuota}:{día}`, así en la campana queda una sola vez. En cada
vuelta, mientras la cuota siga sin pagarse, se vuelve a enviar por Web Push a cada navegador
suscrito (`suscripcion_push`), firmada con VAPID (`VAPID_CLAVE_PRIVADA`, se genera con
`pnpm vapid:claves`) y con 10 minutos de vigencia. Cada vuelta lleva su propia etiqueta, así sus
avisos se suman a los anteriores en el dispositivo aunque no se hayan abierto ni descartado. Si el
servicio de avisos responde 404 o 410, la suscripción se olvida. Sin clave VAPID, los avisos llegan
solo a la campana.

**Lo vencido, una vez al día.** La misma tarea avisa de cada cuota que ya venció y sigue sin pago
vigente («Venció ayer», «Vencida hace 3 días»), con la clave `vencida:{deuda}:{cuota}:{día}`: la
primera vuelta del día la guarda en la campana y la envía al dispositivo; las demás vueltas de ese
día ya la encuentran y no la repiten. Ese aviso dura hasta el fin del día, así que un dispositivo
apagado a las 7:00 lo recibe al encenderse. Se repite cada día hasta que se registre el pago o la
deuda deje de estar registrada (anulada, por ejemplo).

</details>

<details>
<summary><b>Lo que se muestra y el reporte mensual</b></summary>

«Por pagar», el Resumen y Mi jornada muestran por defecto lo que vence hasta fin del mes en curso
más lo atrasado; lo de meses siguientes aparece al llegar su mes. El calendario no muestra las
cuotas con un pago vigente y el historial, sin un estado elegido, oculta las deudas pagadas del todo.
Lo pagado se ve en el reporte mensual: cada cuota cuenta en el mes en que vence y es «pagada»
(confirmada), «por verificar», «pendiente» o «vencida». El PDF (reportlab, A4) usa Manrope y los
tonos de la aplicación; las fuentes estáticas están en `reportes/infraestructura/fuentes/` con su
licencia OFL. Abre con el mes en una frase (cuánto vence, cuánto se pagó, cuánto falta y cuánto
está vencido), sigue con la barra del dinero del mes y la comparación con el mes anterior, y luego:
qué falta pagar (lo vencido primero), lo que sigue sin pagarse de meses anteriores, qué se pagó
(cuándo y quién), a quién se paga y, si hay más de una, el avance por categoría.

**A quién se paga.** La entidad de una cuota es quien la cobra: el emisor que la revisión con IA
leyó del documento, que se descifra al armar el reporte (no se guarda otra copia). Se agrupa por
RUC o, sin RUC, por el nombre sin tildes, mayúsculas ni signos; si el RUC es el de un proveedor
registrado (aunque esté archivado), lleva el nombre del proveedor. Sin emisor leído va a «Otras».
Cada entidad trae las mismas cifras que un mes (total, pagado, por pagar, vencido y cuotas).

`GET /panel` entrega al gerente las cifras del mes en curso (`mes`: total, pagado, por verificar,
por pagar, vencido y lo atrasado de meses anteriores) y a los dos roles cada cuota que falta pagar,
con el pedido del gerente y el motivo de la última devolución, si los hay, cuándo se registró la
deuda (`registrada_en`) y quién la cobra (`entidad`, como en el reporte mensual).

**El reporte por correo.** `POST /reportes/mensual/{mes}/correo` arma el mismo PDF y lo envía por
SMTP con un resumen en HTML: sin `para`, al correo de la cuenta del gerente, que queda como
`Reply-To`. A lo más 5 direcciones por envío y `LIMITE_ENVIO_REPORTES` envíos por hora (10). El SMTP
se configura con `CORREO_SMTP_HOST`, `CORREO_SMTP_PUERTO`, `CORREO_SMTP_USUARIO`,
`CORREO_SMTP_CLAVE`, `CORREO_SMTP_SEGURIDAD` (`starttls`, `ssl` o `ninguna`) y `CORREO_REMITENTE`.
En desarrollo, Mailpit (`pnpm services:up`) atrapa los correos y se ven en http://localhost:8025;
sin host, el envío responde 503 `CORREO_NO_DISPONIBLE`. En producción sirve, por ejemplo, Amazon
SES (puerto 587, STARTTLS y sus credenciales SMTP, con el dominio verificado).

</details>

<details>
<summary><b>Sobres cifrados, proveedores y tarjeta</b></summary>

**Sobres cifrados** (`core/sobre.py`). La tarjeta y los datos de los proveedores viajan cifrados
dentro del cuerpo, además de HTTPS. El servidor tiene un par ECDH P-256 estable, derivado de
`CLAVE_CIFRADO_DATOS`; el navegador crea un par efímero por operación (la privada no es extraíble)
y de ECDH + HKDF-SHA256 sale una clave AES-256-GCM. El dato asociado ata el sobre a su propósito y
a la cuenta, y el contenido lleva `emitido_en`: un sobre de otra cuenta, de otro propósito o de
hace más de 5 minutos responde 400 `SOBRE_INVALIDO`. La respuesta vuelve sellada para la clave
efímera que manda el navegador en `X-Clave-Sobre` (sin ella, 400 `CLAVE_SOBRE_REQUERIDA`).

**Proveedores.** Razón social y RUC (11 dígitos, prefijo y dígito verificador de SUNAT), nombre
comercial, contacto, teléfono, correo y dirección, y sus medios de pago: billetera (Yape o Plin, un
celular de 9 dígitos) y cuenta bancaria (banco, tipo, moneda, número y CCI de 20 dígitos). Todo se
guarda cifrado con AES-256-GCM y el contexto de su fila; el RUC se hace único por espacio y se busca
por su huella HMAC. Hasta 200 activos; archivar uno deja de reconocerlo. La auditoría guarda solo el
id y el nombre.

**Reconocer al proveedor.** Al consultar un documento analizado, si el RUC del emisor que leyó la IA
es el de un proveedor activo del espacio, `GET /documentos/{id}` lo devuelve en `proveedor`. Por
ahora solo se reconoce: el pago directo con la tarjeta vendrá después.

**Tarjeta de pagos.** Solo para pruebas: PCI DSS no permite guardar el código de seguridad de una
tarjeta real. Número, titular y vencimiento van en un JSON cifrado y el código de seguridad en su
propia columna con su propio contexto, que ninguna consulta para mostrar la tarjeta lee: solo se
usará dentro del servidor al pagar. El número completo se revela con la contraseña (cada intento
cuenta en `LIMITE_TARJETA`) y queda en la auditoría.

</details>

<details>
<summary><b>Validaciones de datos personales</b></summary>

- DNI: 8 dígitos. Carné de extranjería: de 9 a 12 letras o dígitos.
- Celular peruano: 9 dígitos que empiezan con 9; se acepta con `+51` y se guarda sin él.
- Correo: usuario, `@` y dominio con extensión (solo se comprueba la forma, no se envía nada).
- Nombres y apellidos: solo letras, espacios, apóstrofo, punto o guion.

</details>

<details>
<summary><b>Mi cuenta</b></summary>

Cada cuenta consulta y actualiza solo sus propios datos; las rutas exigen la incorporación
completa. Las reglas viven en `acceso/dominio/cuenta.py`:

- Solo cuenta como cambio lo que difiere tras normalizar; si nada cambia, 422 `SIN_CAMBIOS`.
- El número de documento no se cambia (`DOCUMENTO_NO_MODIFICABLE`). La única excepción es pasar
  de DNI a carné de extranjería, con `confirmar_cambio_documento: true`; queda en la auditoría como
  `DOCUMENTO_CAMBIADO`.
- Cambiar el correo, el documento o el usuario pide `contrasena_actual`. Un intento con una
  contraseña incorrecta queda como `CONFIRMACION_CONTRASENA_FALLIDA`.
- El nombre como figura en los recibos (cifrado) es solo del gerente.
- El usuario se cambia como máximo 3 veces por mes calendario en la zona de `TIMEZONE`; el cuarto
  intento responde 409 `LIMITE_CAMBIOS_USUARIO` con `renews_at`. Los cambios quedan en
  `cambio_nombre_usuario`, que solo admite inserciones.
- La auditoría guarda qué campos cambiaron, nunca sus valores.

</details>

## Despliegue

`infra/aws/` describe con **Terraform** un despliegue completo en una sola instancia de AWS:

```mermaid
flowchart LR
    U((Navegador)) -- HTTPS --> R53[Route 53<br>deconsta.andr2116d.online] --> EIP[IP elástica]
    subgraph EC2 [EC2 · Docker Compose]
        Caddy[client · Caddy<br>Let's Encrypt] --> API[server]
        API --> PG[(postgres)] & RD[(redis)]
        RD --> WD[worker · documentos] & WP[worker · pagos]
    end
    EIP --> Caddy
    API & WD & WP --> S3[(S3 privado<br>archivos cifrados)]
    WD & WP --> IA[[Claude API]]
```

- **Red:** VPC propia y un grupo de seguridad que solo abre 80 y 443. Sin SSH: la administración va por SSM.
- **Instancia:** CPU dedicada para el OCR (`c7i.2xlarge` por defecto), disco cifrado, IMDSv2 obligatorio y swap de respaldo. Los núcleos se reparten entre los procesos de los dos workers (`OCR_HILOS`).
- **Secretos:** Terraform genera las tres claves de cifrado y la contraseña de Postgres; la aplicación usa un usuario IAM limitado a su bucket. Todo queda en el estado de Terraform, que nunca va al repositorio.
- **Código:** se sube como `git archive` a un bucket de despliegue y la instancia lo construye al arrancar.
- **Pagos desde el celular:** con `servicio_pagos_url` y `servicio_pagos_token`, el `.env` enciende
  Pagar con Yape y la API llama por Tailscale al servicio de pagos de la Mac. La instancia está en
  la red de Tailscale con `tag:deconsta-aws`, que solo puede entrar al puerto 8765 de la Mac
  (Tailscale se instala aparte, por SSM; una instancia nueva lo necesita otra vez).
- **Dominio:** `var.dominio` (por defecto `deconsta.andr2116d.online`) tiene su propia zona en Route 53,
  con un registro A a la IP elástica y un CAA que solo permite Let's Encrypt. El dominio padre la
  delega con los cuatro NS de `terraform output servidores_dns`; cuando resuelve, Caddy obtiene el
  certificado. Con `dominio=""`, se usa `<ip>.sslip.io` sin comprar dominio.

```sh
git archive --format=tar.gz -o infra/aws/codigo.tar.gz HEAD   # desde la raíz del repositorio
cd infra/aws
terraform init
terraform apply -var="codigo=codigo.tar.gz" -var="anthropic_api_key=..."   # o TF_VAR_*
terraform output url
terraform output servidores_dns   # NS que se registran en el DNS del dominio padre
```

> [!WARNING]
> `terraform.tfstate` guarda las claves de cifrado y las credenciales en texto plano. Guárdalo en un
> backend remoto cifrado o fuera de cualquier carpeta sincronizada; el `.gitignore` ya lo excluye.

La imagen del server (`Dockerfile`) es la misma para la API y los workers: lleva PaddleOCR, corre
con un usuario sin privilegios y guarda los modelos en un volumen. Detrás de un proxy, uvicorn debe
arrancar con `--proxy-headers --forwarded-allow-ips=<ip del proxy>` para que el límite por IP use
la IP real. En producción: `ENTORNO=produccion`, `COOKIE_SEGURA=true`, `IA_PROVEEDOR=api` y HTTPS
en el borde.

El adaptador de archivos funciona con cualquier bucket compatible con S3 (AWS S3, Railway Buckets,
SeaweedFS en local) con `S3_ESTILO_RUTA` según el proveedor.

## Dependencias

```sh
uv add <paquete>           # dependencia de producción
uv add --dev <paquete>     # dependencia de desarrollo
uv remove <paquete>
uv lock --upgrade          # actualizar versiones
```

En cada PR, `deptry` detecta dependencias sin usar o sin declarar; `pip-audit` corre cada semana en la CI.
