import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { respuesta, simularFetch } from '@/features/acceso/__tests__/respuestas'
import { useCategoriasStore } from '@/features/categorias/stores/categorias'

import FormularioDeuda from '../components/FormularioDeuda.vue'
import { errorTasa, moraPorDia, tasa } from '../mora'
import type { OpcionesRegistro } from '../types'

const OPCIONES: OpcionesRegistro = {
  simple: true,
  pago_celular: true,
  proveedores: [
    { id: 'p1', nombre: 'Hidrandina', mora_diaria: '1.00' },
    { id: 'p2', nombre: 'Sedapal', mora_diaria: null },
  ],
}

function montar() {
  return mount(FormularioDeuda, {
    props: { documento: null, rol: 'asistente', opciones: OPCIONES },
    attachTo: document.body,
  })
}

const campo = (formulario: ReturnType<typeof montar>, etiqueta: string) => {
  const label = formulario.findAll('label').find((l) => l.text().startsWith(etiqueta))
  return formulario.get(`#${label!.attributes('for')}`)
}

describe('La mora diaria', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    useCategoriasStore().categorias = []
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    document.body.innerHTML = ''
  })

  it('valida y explica el porcentaje como el backend', () => {
    expect(errorTasa('')).toBeNull()
    expect(errorTasa('1,5')).toBeNull()
    expect(errorTasa('0')).not.toBeNull()
    expect(errorTasa('12')).not.toBeNull()
    expect(errorTasa('0.125')).not.toBeNull()
    expect(errorTasa('uno')).not.toBeNull()
    expect(tasa('1.00')).toBe('1 %')
    expect(tasa('0.50')).toBe('0.5 %')
    expect(moraPorDia('250', '1')).toBe(2.5)
  })

  it('la mora del proveedor se aplica sola y solo se puede desactivar', async () => {
    const fetch = simularFetch(
      respuesta(201, { deuda: {}, avisos: [] }),
      respuesta(201, { deuda: {}, avisos: [] }),
    )
    const formulario = montar()
    await campo(formulario, 'Concepto').setValue('Luz del local')
    await campo(formulario, 'Importe').setValue('250')
    await campo(formulario, 'Vence el').setValue('2026-12-30')

    await campo(formulario, 'Proveedor').setValue('p1')
    expect(formulario.text()).toContain('Cobra 1 % diario de mora')
    expect(formulario.text()).toContain('Cada día de atraso suma S/ 2.50')
    // No hay porcentaje que escribir: solo el interruptor.
    expect(formulario.findAll('label').some((l) => l.text().startsWith('Mora diaria'))).toBe(false)
    await formulario.get('form').trigger('submit')
    await flushPromises()
    expect(JSON.parse(fetch.mock.calls[0]![1]!.body as string).mora_diaria).toBe('1')

    await formulario.get('input[role="switch"]').setValue(false)
    expect(formulario.text()).toContain('Esta deuda se registrará sin mora.')
    await formulario.get('form').trigger('submit')
    await flushPromises()
    expect(JSON.parse(fetch.mock.calls[1]![1]!.body as string).mora_diaria).toBeNull()
  })

  it('sin mora del proveedor se escribe a mano', async () => {
    const fetch = simularFetch(respuesta(201, { deuda: {}, avisos: [] }))
    const formulario = montar()
    await campo(formulario, 'Concepto').setValue('Agua')
    await campo(formulario, 'Importe').setValue('80')
    await campo(formulario, 'Vence el').setValue('2026-12-30')
    await campo(formulario, 'Proveedor').setValue('p2')

    await campo(formulario, 'Mora diaria').setValue('0.5')
    await formulario.get('form').trigger('submit')
    await flushPromises()

    expect(JSON.parse(fetch.mock.calls[0]![1]!.body as string).mora_diaria).toBe('0.5')
  })

  it('una mora fuera de rango no se envía', async () => {
    const fetch = simularFetch(respuesta(201, { deuda: {}, avisos: [] }))
    const formulario = montar()
    await campo(formulario, 'Mora diaria').setValue('15')

    await formulario.get('form').trigger('submit')
    await flushPromises()

    expect(fetch).not.toHaveBeenCalled()
    expect(formulario.text()).toContain('La mora diaria va de 0.01 % a 10 %.')
  })
})
