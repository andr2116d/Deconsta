import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { respuesta, SESION_HABILITADA, simularFetch } from '@/features/acceso/__tests__/respuestas'
import { useSesionStore } from '@/features/acceso/stores/sesion'
import PrivacidadView from '@/features/cuenta/views/PrivacidadView.vue'

import FranjaModoPrueba from '../components/FranjaModoPrueba.vue'

const APAGADO = { activo: false, desde: null }
const ACTIVO = { activo: true, desde: '2026-12-15T10:00:00Z' }

function comoGerente() {
  useSesionStore().sesion = {
    ...SESION_HABILITADA,
    usuario: { ...SESION_HABILITADA.usuario, rol: 'gerente' },
  } as never
}

describe('El modo prueba', () => {
  beforeEach(() => setActivePinia(createPinia()))
  afterEach(() => {
    vi.unstubAllGlobals()
    document.body.innerHTML = ''
  })

  it('la franja aparece solo mientras está activo', async () => {
    simularFetch(respuesta(200, ACTIVO))
    const franja = mount(FranjaModoPrueba)
    await flushPromises()
    expect(franja.text()).toContain('Modo prueba')

    setActivePinia(createPinia())
    simularFetch(respuesta(200, APAGADO))
    const sin = mount(FranjaModoPrueba)
    await flushPromises()
    expect(sin.text()).toBe('')
  })

  it('el gerente lo descubre tocando cinco veces el título y lo activa', async () => {
    comoGerente()
    const fetch = simularFetch(respuesta(200, []), respuesta(200, APAGADO), respuesta(200, ACTIVO))
    const vista = mount(PrivacidadView, { attachTo: document.body })
    await flushPromises()
    expect(vista.text()).not.toContain('Activar el modo prueba')

    const titulo = vista.get('h2')
    for (let i = 0; i < 5; i++) await titulo.trigger('click')
    expect(vista.text()).toContain('Activar el modo prueba')

    await vista
      .findAll('button')
      .find((b) => b.text().includes('Activar'))!
      .trigger('click')
    await flushPromises()

    const [ruta, opciones] = fetch.mock.calls[2]!
    expect(String(ruta)).toContain('/reglas/modo-prueba')
    expect(opciones).toMatchObject({ method: 'PUT', body: JSON.stringify({ activo: true }) })
    expect(vista.text()).toContain('Apagar el modo prueba')
  })

  it('a una asistente no se le revela', async () => {
    useSesionStore().sesion = SESION_HABILITADA as never
    simularFetch(respuesta(200, []))
    const vista = mount(PrivacidadView, { attachTo: document.body })
    await flushPromises()

    for (let i = 0; i < 5; i++) await vista.get('h2').trigger('click')

    expect(vista.text()).not.toContain('modo prueba')
  })
})
