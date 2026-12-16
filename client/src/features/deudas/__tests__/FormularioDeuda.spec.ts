import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { respuesta, simularFetch } from '@/features/acceso/__tests__/respuestas'
import { useCategoriasStore } from '@/features/categorias/stores/categorias'

import FormularioDeuda from '../components/FormularioDeuda.vue'
import type { Documento, Propuesta } from '../types'

const PROPUESTA: Propuesta = {
  tipo: 'recibo_servicio',
  concepto: 'Luz Hidrandina setiembre 2026',
  emisor: 'Hidrandina S.A.',
  titular_nombre: 'RAMOS DIAZ VALENTINA',
  titular_tipo_documento: null,
  titular_numero_documento: null,
  codigo_pago: '54871236',
  numero_documento: 'S001-00451236',
  periodo: '2026-09',
  importe: '182.40',
  vence_el: '2026-10-28',
  cuotas: [],
  categoria: null,
  categoria_nueva: null,
  lugar_pago: 'agente',
}

function documento(propuesta: Propuesta | null = PROPUESTA): Documento {
  return {
    id: 'd1',
    estado: 'listo',
    tipo_archivo: 'image/png',
    nombre_archivo: 'recibo.png',
    tamano: 1000,
    paginas: 1,
    subido_en: '2026-10-21T10:00:00Z',
    analizado_en: '2026-10-21T10:00:03Z',
    riesgo: 'bajo',
    senales: [],
    propuesta,
    repetido_de: null,
    deuda_id: null,
  }
}

function montar(doc = documento(), rol: 'gerente' | 'asistente' = 'asistente') {
  return mount(FormularioDeuda, { props: { documento: doc, rol }, attachTo: document.body })
}

const campo = (formulario: ReturnType<typeof montar>, etiqueta: string) => {
  const label = formulario.findAll('label').find((l) => l.text().startsWith(etiqueta))
  return formulario.get(`#${label!.attributes('for')}`)
}

describe('FormularioDeuda', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    useCategoriasStore().categorias = []
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    document.body.innerHTML = ''
  })

  it('llena los campos con lo que se leyó del documento y los envía como texto', async () => {
    const fetch = simularFetch(respuesta(201, { deuda: {}, avisos: [] }))
    const formulario = montar()

    expect((campo(formulario, 'Concepto').element as HTMLInputElement).value).toBe(
      'Luz Hidrandina setiembre 2026',
    )
    // El lugar que propuso el análisis queda marcado; se pueden sumar otros.
    await formulario.get('input[value="billetera"]').setValue(true)
    await formulario.get('form').trigger('submit')
    await flushPromises()

    const cuerpo = JSON.parse(String(fetch.mock.calls[0]?.[1]?.body))
    expect(cuerpo).toMatchObject({
      documento_id: 'd1',
      lugares_pago: ['agente', 'billetera'],
      cuotas: [{ vence_el: '2026-10-28', importe: '182.40' }],
      codigo_pago: '54871236',
      categoria_id: null,
    })
    expect(formulario.emitted('registrada')).toHaveLength(1)
  })

  it('muestra junto a cada campo lo que falta según el backend', async () => {
    simularFetch(
      respuesta(422, {
        code: 'DATOS_INVALIDOS',
        detail: 'Revisa los datos marcados.',
        fields: {
          lugares_pago: 'Elige dónde se puede pagar esta deuda: uno o varios lugares.',
          'cuotas.0.importe': 'Escribe el importe en soles.',
          'cuotas.0.vence_el': 'Indica la fecha de vencimiento.',
        },
      }),
    )
    const formulario = montar(documento(null))

    await formulario.get('form').trigger('submit')
    await flushPromises()

    expect(formulario.text()).toContain('Elige dónde se puede pagar esta deuda')
    expect(formulario.text()).toContain('Escribe el importe en soles.')
    expect(formulario.text()).toContain('Indica la fecha de vencimiento.')
    expect(formulario.get('#vence-el').attributes('aria-invalid')).toBe('true')
    expect(formulario.emitted('registrada')).toBeUndefined()
  })

  it('avisa a la asistente que corregir el importe pide la autorización del gerente', async () => {
    const formulario = montar()
    expect(formulario.text()).not.toContain('deberá autorizar')

    await campo(formulario, 'Importe').setValue('82.40')

    expect(formulario.text()).toContain('tu gerente deberá autorizar esta deuda')
  })

  it('una deuda ya vencida se registra igual, con el aviso de la posible mora', async () => {
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(new Date(2026, 9, 21, 12))
    try {
      const formulario = montar()
      expect(formulario.text()).not.toContain('si cobra mora')

      await formulario.get('#vence-el').setValue('2026-10-10')

      expect(formulario.text()).toContain('Venció hace 11 días')
      expect(formulario.text()).toContain('si cobra mora')
      expect(formulario.get('button[type="submit"]').attributes('disabled')).toBeUndefined()
    } finally {
      vi.useRealTimers()
    }
  })

  it('un cronograma abre las cuotas con sus importes distintos', () => {
    const formulario = montar(
      documento({
        ...PROPUESTA,
        tipo: 'cronograma',
        cuotas: [
          { numero: 1, vence_el: '2026-11-15', importe: '350.00' },
          { numero: 2, vence_el: '2026-12-15', importe: '362.75' },
        ],
      }),
    )

    expect(formulario.get('input[type="checkbox"]').element).toHaveProperty('checked', true)
    expect(formulario.text()).toContain('2 cuotas')
    expect(formulario.text()).toMatch(/S\/\s712\.75/)
  })

  it('en el registro simple, con foto, el cronograma conserva sus cuotas', () => {
    const formulario = mount(FormularioDeuda, {
      props: {
        documento: documento({
          ...PROPUESTA,
          tipo: 'cronograma',
          cuotas: [
            { numero: 1, vence_el: '2026-11-15', importe: '350.00' },
            { numero: 2, vence_el: '2026-12-15', importe: '362.75' },
          ],
        }),
        rol: 'asistente',
        opciones: { simple: true, pago_celular: false, proveedores: [] },
      },
      attachTo: document.body,
    })

    expect(formulario.text()).toContain('2 cuotas')
    expect(formulario.text()).toMatch(/S\/\s712\.75/)
  })

  it('sugiere crear la categoría que propuso el análisis o dejarla en Otros', async () => {
    const formulario = montar(
      documento({ ...PROPUESTA, tipo: 'papeleta', categoria_nueva: 'Papeletas' }),
    )

    expect(formulario.text()).toContain('Crea la categoría «Papeletas»')
    await formulario
      .findAll('button')
      .find((b) => b.text() === 'Omitir')!
      .trigger('click')
    expect(formulario.text()).not.toContain('Crea la categoría «Papeletas»')
  })

  it('nombra los tipos nuevos del análisis, como un comprobante de pago', () => {
    const formulario = montar(
      documento({ ...PROPUESTA, tipo: 'comprobante_pago', emisor: 'BCP' }),
      'gerente',
    )
    expect(formulario.text()).toContain('Los llenamos desde tu comprobante de pago de BCP.')
  })
})
