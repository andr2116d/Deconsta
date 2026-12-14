import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import { respuesta, SESION_HABILITADA } from '@/features/acceso/__tests__/respuestas'
import { useSesionStore } from '@/features/acceso/stores/sesion'

import PanelView from '../views/PanelView.vue'

const CUOTA = {
  deuda_id: 'd2',
  concepto: 'Agua de la casa',
  categoria_id: null,
  cuota: 1,
  cuotas: 1,
  importe: '95.50',
  vence_el: '2026-10-25',
  lugares_pago: ['agente'],
  pedido: null,
  devuelta: null,
}

const RESUMEN = {
  hoy: '2026-10-21',
  rol: 'gerente',
  jornada: null,
  resumen: {
    por_pagar: '277.90',
    cuotas_por_pagar: 2,
    vencidas: 1,
    pagado_mes: '182.40',
    pagos_mes: 1,
    pendientes: [
      {
        tipo: 'verificar_pago',
        id: 'p1',
        deuda_id: 'd1',
        concepto: 'Luz de la casa',
        importe: '182.40',
        vence_el: '2026-10-10',
        por: 'Lucía Vega',
        desde: '2026-10-21T10:00:00Z',
      },
      {
        tipo: 'autorizar_deuda',
        id: 'd3',
        deuda_id: 'd3',
        concepto: 'Internet de la casa',
        importe: '320.00',
        vence_el: '2026-10-30',
        por: 'Lucía Vega',
        desde: '2026-10-21T11:00:00Z',
      },
    ],
    cuotas: [
      { ...CUOTA, deuda_id: 'd4', concepto: 'Cable', importe: '182.40', vence_el: '2026-10-10' },
      { ...CUOTA, pedido: { id: 'x', asistente_id: 'a1', asistente: 'Lucía Vega', nota: null } },
    ],
    mes: {
      total: '460.30',
      pagado: '182.40',
      por_verificar: '0',
      por_pagar: '277.90',
      vencido: '182.40',
      atrasado: '0',
      cuotas_atrasadas: 0,
    },
  },
}

const JORNADA = {
  hoy: '2026-10-21',
  rol: 'asistente',
  resumen: null,
  jornada: {
    por_completar: 3,
    devueltas: 1,
    en_manos_del_gerente: 3,
    gerente: 'Valentina Ramos',
    cuotas: [
      { ...CUOTA, deuda_id: 'd5', concepto: 'Seguro', vence_el: '2026-10-30' },
      {
        ...CUOTA,
        pedido: { id: 'x', asistente_id: '1', asistente: 'Lucía Vega', nota: 'Antes del corte.' },
      },
      { ...CUOTA, deuda_id: 'd6', concepto: 'Cable', devuelta: 'Es de otro mes.' },
    ],
    limite: '100.00',
  },
}

function iniciarSesion(rol: 'gerente' | 'asistente') {
  const sesion = useSesionStore()
  sesion.sesion = structuredClone({
    ...SESION_HABILITADA,
    usuario: { ...SESION_HABILITADA.usuario, rol },
  }) as typeof sesion.sesion
}

function simularApi(panel: unknown) {
  vi.stubGlobal(
    'fetch',
    vi.fn<typeof fetch>((entrada) =>
      Promise.resolve(respuesta(200, String(entrada).endsWith('/panel') ? panel : [])),
    ),
  )
}

async function montar() {
  const vacia = { template: '<p />' }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', name: 'inicio', component: PanelView },
      ...[
        'pagos-por-completar',
        'por-autorizar',
        'por-verificar',
        'mis-registros',
        'historial',
        'registrar-deuda',
        'registrar-pago',
        'inicio-sesion',
      ].map((name) => ({ path: `/${name}`, name, component: vacia })),
    ],
  })
  await router.push('/')
  const vista = mount(
    { template: '<RouterView />' },
    { global: { plugins: [router] }, attachTo: document.body },
  )
  await flushPromises()
  return vista
}

/** El formato de soles separa «S/» con un espacio duro. */
const plano = (texto: string) => texto.replace(/\s/g, ' ')

describe('PanelView', () => {
  beforeEach(() => setActivePinia(createPinia()))
  afterEach(() => {
    vi.unstubAllGlobals()
    document.body.innerHTML = ''
  })

  it('al gerente le dice cuánto falta, lo ordena por lo que apura y lo lleva a cada decisión', async () => {
    iniciarSesion('gerente')
    simularApi(RESUMEN)

    const vista = await montar()

    expect(plano(vista.get('h1').text())).toBe('Falta pagar S/ 277.90.')
    expect(plano(vista.text())).toContain('S/ 182.40 ya venció. 2 cosas esperan tu decisión.')
    expect(vista.text()).toContain('Octubre: 40% pagado')
    expect(vista.findAll('h3').map((h) => h.text())).toEqual([
      'Ya venció',
      'En los próximos 7 días',
    ])
    const decisiones = vista.get('aside').findAll('a').slice(0, 2)
    expect(decisiones.map((a) => a.attributes('href'))).toEqual([
      '/por-verificar?pago=p1',
      '/por-autorizar?deuda=d3',
    ])
    expect(vista.text()).toContain('Pedido a Lucía Vega')
    expect(vista.text()).toContain('Descargar PDF')
  })

  it('a la asistente le ordena el día: lo devuelto, lo pedido y luego el resto', async () => {
    iniciarSesion('asistente')
    simularApi(JORNADA)

    const vista = await montar()

    expect(vista.get('h1').text()).toBe('Lucía, hoy te tocan 2 pagos.')
    const hoy = vista.findAll('ol > li').map((li) => li.text())
    expect(hoy[0]).toContain('Valentina devolvió tu pago: «Es de otro mes.»')
    expect(hoy[0]).toContain('Volver a subir el comprobante')
    expect(hoy[1]).toContain('Valentina te pidió pagarla: «Antes del corte.»')
    expect(vista.text()).toContain('Más adelante este mes')
    expect(vista.text()).toContain('30 oct')
    expect(vista.text()).toContain('3 registros tuyos esperan a Valentina.')
    expect(vista.text()).not.toContain('Descargar PDF')
    const pagar = vista.findAll('a').find((a) => a.text().includes('Ya pagué, subir comprobante'))!
    expect(pagar.attributes('href')).toBe('/registrar-pago?deuda=d2&cuota=1')
  })
})
