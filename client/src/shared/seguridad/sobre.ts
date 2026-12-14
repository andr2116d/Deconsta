/**
 * Sobres cifrados (ver server/app/core/sobre.py): los datos más sensibles viajan cifrados dentro
 * del cuerpo, además de HTTPS. Por cada operación se crea un par ECDH P-256 efímero (la privada no
 * es extraíble); con la pública del servidor se deriva, por HKDF-SHA256, una clave AES-256-GCM. El
 * dato asociado ata el sobre a su propósito y a la cuenta, y el contenido lleva `emitido_en`.
 *
 * La respuesta vuelve sellada para la pública efímera (encabezado X-Clave-Sobre): solo este
 * navegador, y solo durante esta operación, puede abrirla.
 */

import { solicitar } from '@/shared/api/http'

const SAL = new TextEncoder().encode('deconsta-sobre')
const INFO_IDA = new TextEncoder().encode('deconsta-sobre-ida-v1')
const INFO_VUELTA = new TextEncoder().encode('deconsta-sobre-vuelta-v1')
export const ENCABEZADO = 'X-Clave-Sobre'

export interface Sobre {
  clave: string
  nonce: string
  datos: string
}

export interface SobreSellado {
  nonce: string
  datos: string
}

const aB64 = (bytes: ArrayBuffer | Uint8Array) => {
  const lista = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes)
  let binario = ''
  for (const b of lista) binario += String.fromCharCode(b)
  return btoa(binario).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
}

const deB64 = (texto: string): Uint8Array<ArrayBuffer> => {
  const base64 = texto.replace(/-/g, '+').replace(/_/g, '/')
  const binario = atob(base64 + '='.repeat((4 - (base64.length % 4)) % 4))
  const bytes = new Uint8Array(new ArrayBuffer(binario.length))
  for (let i = 0; i < binario.length; i++) bytes[i] = binario.charCodeAt(i)
  return bytes
}

let clavePublica: Promise<CryptoKey> | null = null

/** La clave pública del servidor, pedida una vez por sesión de la página. */
function claveServidor(): Promise<CryptoKey> {
  clavePublica ??= solicitar<{ clave_publica: string }>('/seguridad/clave-sobre')
    .then(({ clave_publica }) =>
      crypto.subtle.importKey(
        'raw',
        deB64(clave_publica),
        { name: 'ECDH', namedCurve: 'P-256' },
        false,
        [],
      ),
    )
    .catch((error: unknown) => {
      clavePublica = null
      throw error
    })
  return clavePublica
}

/** Una operación cifrada: su par efímero sirve para el sobre de ida y para abrir la respuesta. */
export class Operacion {
  private constructor(
    private readonly secreto: CryptoKey,
    readonly clave: string,
    private readonly aad: Uint8Array<ArrayBuffer>,
  ) {}

  static async crear(proposito: string, cuenta: string): Promise<Operacion> {
    const servidor = await claveServidor()
    const par = await crypto.subtle.generateKey({ name: 'ECDH', namedCurve: 'P-256' }, false, [
      'deriveBits',
    ])
    const bits = await crypto.subtle.deriveBits(
      { name: 'ECDH', public: servidor },
      par.privateKey,
      256,
    )
    const secreto = await crypto.subtle.importKey('raw', bits, 'HKDF', false, ['deriveKey'])
    const publica = await crypto.subtle.exportKey('raw', par.publicKey)
    return new Operacion(secreto, aB64(publica), new TextEncoder().encode(`${proposito}|${cuenta}`))
  }

  private llave(info: Uint8Array<ArrayBuffer>, uso: 'encrypt' | 'decrypt') {
    return crypto.subtle.deriveKey(
      { name: 'HKDF', hash: 'SHA-256', salt: SAL, info },
      this.secreto,
      { name: 'AES-GCM', length: 256 },
      false,
      [uso],
    )
  }

  async sellar(contenido: Record<string, unknown>): Promise<Sobre> {
    const nonce = crypto.getRandomValues(new Uint8Array(new ArrayBuffer(12)))
    const claro = new TextEncoder().encode(JSON.stringify({ ...contenido, emitido_en: Date.now() }))
    const cifrado = await crypto.subtle.encrypt(
      { name: 'AES-GCM', iv: nonce, additionalData: this.aad },
      await this.llave(INFO_IDA, 'encrypt'),
      claro,
    )
    return { clave: this.clave, nonce: aB64(nonce), datos: aB64(cifrado) }
  }

  async abrir<T>(sellado: SobreSellado): Promise<T> {
    const claro = await crypto.subtle.decrypt(
      { name: 'AES-GCM', iv: deB64(sellado.nonce), additionalData: this.aad },
      await this.llave(INFO_VUELTA, 'decrypt'),
      deB64(sellado.datos),
    )
    return JSON.parse(new TextDecoder().decode(claro)) as T
  }
}

/** GET o POST sin cuerpo cuya respuesta llega sellada. */
export async function pedirSellado<T>(
  ruta: string,
  proposito: string,
  cuenta: string,
  metodo: 'GET' | 'POST' = 'GET',
): Promise<T> {
  const operacion = await Operacion.crear(proposito, cuenta)
  const sellado = await solicitar<SobreSellado>(ruta, {
    method: metodo,
    headers: { [ENCABEZADO]: operacion.clave },
  })
  return operacion.abrir<T>(sellado)
}

/** POST con el contenido en un sobre; la respuesta también llega sellada. */
export async function enviarSellado<T>(
  ruta: string,
  contenido: Record<string, unknown>,
  proposito: string,
  cuenta: string,
): Promise<T> {
  const operacion = await Operacion.crear(proposito, cuenta)
  const sellado = await solicitar<SobreSellado>(ruta, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', [ENCABEZADO]: operacion.clave },
    body: JSON.stringify(await operacion.sellar(contenido)),
  })
  return operacion.abrir<T>(sellado)
}
