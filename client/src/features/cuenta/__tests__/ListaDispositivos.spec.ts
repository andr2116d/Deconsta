import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { respuesta, simularFetch } from '@/features/acceso/__tests__/respuestas'

import ListaDispositivos from '../components/ListaDispositivos.vue'

const hace = (minutos: number) => new Date(Date.now() - minutos * 60_000).toISOString()
const ACTUAL = {
  id: 'a',
  navegador: 'Chrome en macOS',
  creada_en: hace(60 * 24 * 3),
  usada_en: hace(0),
  expira_en: hace(-60 * 24 * 90),
  recordar: true,
  actual: true,
}
const WINDOWS = {
  ...ACTUAL,
  id: 'b',
  navegador: 'Edge en Windows',
  usada_en: hace(180),
  actual: false,
}
const IPHONE = {
  ...ACTUAL,
  id: 'c',
  navegador: 'Safari en iPhone',
  usada_en: hace(60 * 24 * 5),
  recordar: false,
  actual: false,
}

describe('ListaDispositivos', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('muestra cada dispositivo con su último uso y marca el actual', async () => {
    simularFetch(respuesta(200, [ACTUAL, WINDOWS, IPHONE]))
    const lista = mount(ListaDispositivos)
    await flushPromises()

    const filas = lista.findAll('li').map((f) => f.text())
    expect(filas[0]).toContain('Este dispositivo')
    expect(filas[0]).toContain('Activa ahora')
    expect(filas[1]).toContain('Usada hace 3 horas')
    expect(filas[2]).toContain('Usada hace 5 días')
    expect(filas[2]).toContain('Sesión temporal')
    // Solo se ofrece cerrar los otros dispositivos.
    expect(lista.findAll('li')[0]?.find('button').exists()).toBe(false)
  })

  it('cierra la sesión de otro dispositivo y actualiza la lista', async () => {
    const fetch = simularFetch(
      respuesta(200, [ACTUAL, WINDOWS]),
      respuesta(204),
      respuesta(200, [ACTUAL]),
    )
    const lista = mount(ListaDispositivos)
    await flushPromises()

    await lista.findAll('li')[1]?.find('button').trigger('click')
    await flushPromises()

    expect(fetch.mock.calls[1]?.[0]).toBe('/api/v1/auth/sesiones/b/cierre')
    expect(lista.text()).toContain('Cerraste la sesión en Edge en Windows.')
    expect(lista.findAll('li')).toHaveLength(1)
  })

  it('cierra todas las demás de una vez', async () => {
    const fetch = simularFetch(
      respuesta(200, [ACTUAL, WINDOWS, IPHONE]),
      respuesta(200, { cerradas: 2 }),
      respuesta(200, [ACTUAL]),
    )
    const lista = mount(ListaDispositivos)
    await flushPromises()

    await lista
      .findAll('button')
      .find((b) => b.text().includes('todos los demás'))
      ?.trigger('click')
    await flushPromises()

    expect(fetch.mock.calls[1]?.[0]).toBe('/api/v1/auth/sesiones/cierre')
    expect(lista.text()).toContain('Cerraste la sesión en 2 dispositivos.')
  })

  it('si la sesión ya terminó, avisa para volver a ingresar', async () => {
    simularFetch(respuesta(401, { code: 'NO_AUTENTICADO', detail: 'Tu sesión terminó.' }))
    const lista = mount(ListaDispositivos)
    await flushPromises()
    expect(lista.emitted('sesion-terminada')).toHaveLength(1)
  })
})
