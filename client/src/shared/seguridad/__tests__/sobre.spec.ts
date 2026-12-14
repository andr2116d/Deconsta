import { afterEach, describe, expect, it, vi } from 'vitest'

import { respuesta } from '@/features/acceso/__tests__/respuestas'

const SAL = new TextEncoder().encode('deconsta-sobre')
const b64 = (bytes: ArrayBuffer) =>
  btoa(String.fromCharCode(...new Uint8Array(bytes)))
    .replace(/\+/g, '-')
    .replace(/\//g, '_')
    .replace(/=+$/, '')
const deB64 = (texto: string) => {
  const base = texto.replace(/-/g, '+').replace(/_/g, '/')
  const bin = atob(base + '='.repeat((4 - (base.length % 4)) % 4))
  return Uint8Array.from(bin, (c) => c.charCodeAt(0))
}

/** El lado del servidor, con WebCrypto, para comprobar que los dos llegan a la misma clave. */
async function servidor() {
  const par = await crypto.subtle.generateKey({ name: 'ECDH', namedCurve: 'P-256' }, true, [
    'deriveBits',
  ])
  const publica = b64(await crypto.subtle.exportKey('raw', par.publicKey))
  async function llave(clienteB64: string, info: string, uso: KeyUsage) {
    const cliente = await crypto.subtle.importKey(
      'raw',
      deB64(clienteB64),
      { name: 'ECDH', namedCurve: 'P-256' },
      false,
      [],
    )
    const bits = await crypto.subtle.deriveBits(
      { name: 'ECDH', public: cliente },
      par.privateKey,
      256,
    )
    const base = await crypto.subtle.importKey('raw', bits, 'HKDF', false, ['deriveKey'])
    return crypto.subtle.deriveKey(
      { name: 'HKDF', hash: 'SHA-256', salt: SAL, info: new TextEncoder().encode(info) },
      base,
      { name: 'AES-GCM', length: 256 },
      false,
      [uso],
    )
  }
  return { publica, llave }
}

describe('sobres', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    vi.resetModules()
  })

  it('cifra la ida y abre la vuelta con la misma clave efímera', async () => {
    const srv = await servidor()
    const aad = new TextEncoder().encode('tarjeta|u1')
    let recibido: Record<string, unknown> | null = null
    const api = vi.fn<typeof fetch>(async (entrada, opciones) => {
      if (String(entrada).endsWith('/seguridad/clave-sobre'))
        return respuesta(200, { clave_publica: srv.publica })
      const sobre = JSON.parse(String(opciones?.body))
      const ida = await srv.llave(sobre.clave, 'deconsta-sobre-ida-v1', 'decrypt')
      recibido = JSON.parse(
        new TextDecoder().decode(
          await crypto.subtle.decrypt(
            { name: 'AES-GCM', iv: deB64(sobre.nonce), additionalData: aad },
            ida,
            deB64(sobre.datos),
          ),
        ),
      )
      const clave = new Headers(opciones?.headers).get('X-Clave-Sobre')!
      const vuelta = await srv.llave(clave, 'deconsta-sobre-vuelta-v1', 'encrypt')
      const iv = crypto.getRandomValues(new Uint8Array(12))
      const datos = await crypto.subtle.encrypt(
        { name: 'AES-GCM', iv, additionalData: aad },
        vuelta,
        new TextEncoder().encode(JSON.stringify({ ultimos: '1111' })),
      )
      return respuesta(200, { nonce: b64(iv.buffer), datos: b64(datos) })
    })
    vi.stubGlobal('fetch', api)
    const { enviarSellado } = await import('../sobre')

    const abierto = await enviarSellado('/cuenta/tarjeta', { cvv: '123' }, 'tarjeta', 'u1')

    expect(abierto).toEqual({ ultimos: '1111' })
    expect(recibido).toMatchObject({ cvv: '123' })
    expect(typeof recibido!.emitido_en).toBe('number')
    // Lo que viajó no lleva el dato en claro.
    expect(String(api.mock.calls[1]?.[1]?.body)).not.toContain('123')
  })

  it('no abre una respuesta de otro propósito', async () => {
    const srv = await servidor()
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>(async (entrada, opciones) => {
        if (String(entrada).endsWith('/seguridad/clave-sobre'))
          return respuesta(200, { clave_publica: srv.publica })
        const clave = new Headers(opciones?.headers).get('X-Clave-Sobre')!
        const vuelta = await srv.llave(clave, 'deconsta-sobre-vuelta-v1', 'encrypt')
        const iv = crypto.getRandomValues(new Uint8Array(12))
        const datos = await crypto.subtle.encrypt(
          { name: 'AES-GCM', iv, additionalData: new TextEncoder().encode('otro|u1') },
          vuelta,
          new TextEncoder().encode('{}'),
        )
        return respuesta(200, { nonce: b64(iv.buffer), datos: b64(datos) })
      }),
    )
    const { pedirSellado } = await import('../sobre')
    await expect(pedirSellado('/cuenta/tarjeta', 'tarjeta', 'u1')).rejects.toBeTruthy()
  })
})
