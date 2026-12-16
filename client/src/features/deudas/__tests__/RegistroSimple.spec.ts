import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { respuesta, simularFetch } from '@/features/acceso/__tests__/respuestas'
import { useCategoriasStore } from '@/features/categorias/stores/categorias'

import FormularioDeuda from '../components/FormularioDeuda.vue'
import type { OpcionesRegistro } from '../types'

const OPCIONES: OpcionesRegistro = {
  simple: true,
  pago_celular: true,
  proveedores: [{ id: 'p1', nombre: 'Hidrandina' }],
}

function montar(opciones: OpcionesRegistro = OPCIONES, rol: 'gerente' | 'asistente' = 'asistente') {
  return mount(FormularioDeuda, {
    props: { documento: null, rol, opciones },
    attachTo: document.body,
  })
}

const campo = (formulario: ReturnType<typeof montar>, etiqueta: string) => {
  const label = formulario.findAll('label').find((l) => l.text().startsWith(etiqueta))
  return formulario.get(`#${label!.attributes('for')}`)
}

async function llenar(formulario: ReturnType<typeof montar>) {
  await campo(formulario, 'Concepto').setValue('Útiles de oficina')
  await campo(formulario, 'Importe').setValue('250')
  await campo(formulario, 'Vence el').setValue('2026-12-30')
}

describe('Registro simple de una deuda', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    useCategoriasStore().categorias = []
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    document.body.innerHTML = ''
  })

  it('sin foto pide lo mínimo: sin cuotas, titular, código ni lugares de pago', () => {
    const formulario = montar()

    const texto = formulario.text()
    expect(texto).toContain('Proveedor (opcional)')
    for (const oculto of ['Se paga en cuotas', 'Titular del documento', '¿Dónde se puede pagar?'])
      expect(texto).not.toContain(oculto)
    // Sin proveedor elegido, solo «Registrar deuda».
    expect(texto).not.toContain('Registrar y pagar')
  })

  it('registra sin documento ni lugares de pago', async () => {
    const fetch = simularFetch(respuesta(201, { deuda: {}, avisos: [] }))
    const formulario = montar()
    await llenar(formulario)

    await formulario.get('form').trigger('submit')
    await flushPromises()

    const cuerpo = JSON.parse(fetch.mock.calls[0]![1]!.body as string)
    expect(cuerpo).toMatchObject({
      documento_id: null,
      proveedor_id: null,
      lugares_pago: [],
      cuotas: [{ vence_el: '2026-12-30', importe: '250' }],
    })
    expect(formulario.emitted('registrada')![0]![1]).toBe(false)
  })

  it('con un proveedor, «Registrar y pagar» la registra y pide pagarla', async () => {
    const fetch = simularFetch(respuesta(201, { deuda: {}, avisos: [] }))
    const formulario = montar()
    await llenar(formulario)
    await campo(formulario, 'Proveedor').setValue('p1')

    const pagar = formulario
      .findAllComponents({ name: 'BaseBoton' })
      .find((b) => b.text().includes('Registrar y pagar'))!
    await pagar.trigger('click')
    await flushPromises()

    expect(JSON.parse(fetch.mock.calls[0]![1]!.body as string).proveedor_id).toBe('p1')
    expect(formulario.emitted('registrada')![0]![1]).toBe(true)
  })

  it('al gerente no le ofrece «Registrar y pagar»: solo registra', async () => {
    const formulario = montar(OPCIONES, 'gerente')
    await campo(formulario, 'Proveedor').setValue('p1')

    expect(formulario.text()).not.toContain('Registrar y pagar')
  })

  it('sin pago desde el celular no ofrece «Registrar y pagar»', async () => {
    const formulario = montar({ ...OPCIONES, pago_celular: false })
    await campo(formulario, 'Proveedor').setValue('p1')

    expect(formulario.text()).not.toContain('Registrar y pagar')
  })
})
