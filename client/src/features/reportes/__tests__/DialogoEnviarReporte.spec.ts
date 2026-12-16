import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { respuesta } from '@/features/acceso/__tests__/respuestas'
import { useCuentaStore } from '@/features/cuenta/stores/cuenta'
import type { Cuenta } from '@/features/cuenta/types'

import DialogoEnviarReporte from '../components/DialogoEnviarReporte.vue'

async function montar() {
  const cuenta = useCuentaStore()
  cuenta.cuenta = { id: '1', correo: 'valentina@ejemplo.pe' } as Cuenta
  const dialogo = mount(DialogoEnviarReporte, {
    props: { abierto: false, mes: '2026-12' },
    attachTo: document.body,
  })
  await dialogo.setProps({ abierto: true })
  return dialogo
}

describe('DialogoEnviarReporte', () => {
  beforeEach(() => setActivePinia(createPinia()))
  afterEach(() => {
    vi.unstubAllGlobals()
    document.body.innerHTML = ''
  })

  it('envía a la cuenta y a otro correo, con el mensaje', async () => {
    const api = vi.fn<typeof fetch>(() =>
      Promise.resolve(
        respuesta(200, { enviado_a: ['valentina@ejemplo.pe', 'contadora@estudio.pe'] }),
      ),
    )
    vi.stubGlobal('fetch', api)
    const dialogo = await montar()

    expect(dialogo.text()).toContain('valentina@ejemplo.pe (tú)')
    await dialogo.find('input[type="email"]').setValue(' Contadora@Estudio.pe ')
    await dialogo.find('input[type="email"]').trigger('keydown.enter')
    await dialogo.find('textarea').setValue('Te paso el reporte.')
    await dialogo.find('form').trigger('submit')
    await flushPromises()

    const [ruta, opciones] = api.mock.calls[0] as [string, RequestInit]
    expect(ruta).toBe('/api/v1/reportes/mensual/2026-12/correo')
    expect(JSON.parse(String(opciones.body))).toEqual({
      para: ['valentina@ejemplo.pe', 'contadora@estudio.pe'],
      mensaje: 'Te paso el reporte.',
    })
    expect(dialogo.emitted('enviado')?.[0]).toEqual([
      ['valentina@ejemplo.pe', 'contadora@estudio.pe'],
      '2026-12',
    ])
  })

  it('deja elegir otro mes', async () => {
    const api = vi.fn<typeof fetch>(() =>
      Promise.resolve(respuesta(200, { enviado_a: ['valentina@ejemplo.pe'] })),
    )
    vi.stubGlobal('fetch', api)
    const dialogo = await montar()
    const opciones = dialogo.findAll('select option').map((o) => o.attributes('value'))
    expect(opciones).toContain('2026-12')
    const anterior = opciones.find((m) => m !== '2026-12')!

    await dialogo.find('select').setValue(anterior)
    await dialogo.find('form').trigger('submit')
    await flushPromises()

    expect(api.mock.calls[0]![0]).toBe(`/api/v1/reportes/mensual/${anterior}/correo`)
    expect(dialogo.emitted('enviado')?.[0]?.[1]).toBe(anterior)
  })

  it('no envía sin destinatarios y explica un correo mal escrito', async () => {
    const api = vi.fn<typeof fetch>()
    vi.stubGlobal('fetch', api)
    const dialogo = await montar()

    await dialogo.find('input[type="checkbox"]').setValue(false)
    await dialogo.find('form').trigger('submit')
    expect(dialogo.text()).toContain('Elige al menos un correo.')

    await dialogo.find('input[type="email"]').setValue('sin-arroba')
    await dialogo.find('input[type="email"]').trigger('keydown.enter')
    expect(dialogo.text()).toContain('Revisa ese correo')
    expect(api).not.toHaveBeenCalled()
  })

  it('si el servidor no puede enviar, lo dice', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>(() =>
        Promise.resolve(
          respuesta(503, {
            code: 'CORREO_NO_DISPONIBLE',
            detail: 'No pudimos enviar el correo ahora.',
          }),
        ),
      ),
    )
    const dialogo = await montar()
    await dialogo.find('form').trigger('submit')
    await flushPromises()
    expect(dialogo.text()).toContain('No pudimos enviar el correo ahora.')
    expect(dialogo.emitted('enviado')).toBeUndefined()
  })
})
