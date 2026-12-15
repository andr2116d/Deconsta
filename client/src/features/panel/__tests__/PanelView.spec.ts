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
  registrada_en: '2026-10-02T15:30:00Z',
  entidad: 'Sedapal',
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
      {
        ...CUOTA,
        deuda_id: 'd4',
        concepto: 'Cable',
        importe: '182.40',
        vence_el: '2026-10-10',
        entidad: null,
      },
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

  it('al gerente le lista lo que falta pagar y cada fila lleva a pagarla', async () => {
    iniciarSesion('gerente')
    simularApi(RESUMEN)

    const vista = await montar()

    expect(plano(vista.get('h1').text())).toBe('Falta pagar S/ 277.90.')
    expect(plano(vista.text())).toContain('S/ 182.40 ya venció.')
    expect(vista.text()).not.toContain('tu decisión')
    expect(vista.find('aside').exists()).toBe(false)
    expect(vista.text()).not.toContain('40% pagado')
    const filas = vista.findAll('tbody tr').map((f) => plano(f.text()))
    expect(filas).toHaveLength(2)
    expect(filas[0]).toContain('Cable')
    expect(filas[0]).toContain('Sin dato')
    expect(filas[0]).toMatch(/10 oct\.? 2026/)
    expect(filas[0]).toContain('Hace 11 días')
    expect(filas[0]).toContain('S/ 182.40')
    expect(filas[1]).toContain('Agua de la casa')
    expect(filas[1]).toContain('Sedapal')
    expect(filas[1]).toContain('Faltan 4 días')
    expect(filas[1]).toMatch(/2 oct\.? 2026/)
    expect(filas[1]).toContain('Le pediste a Lucía que la pague')
    expect(vista.get('a[aria-label="Pagar Cable"]').attributes('href')).toBe(
      '/registrar-pago?deuda=d4&cuota=1',
    )
    expect(vista.text()).toContain('Descargar PDF')
  })

  it('filtra la lista por vencimiento y dice cuánto suma cada grupo', async () => {
    iniciarSesion('gerente')
    simularApi(RESUMEN)
    const vista = await montar()

    const filtro = (nombre: string) =>
      vista
        .get('[role="group"][aria-label="Filtrar por vencimiento"]')
        .findAll('button')
        .find((b) => b.text().startsWith(nombre))!
    expect(plano(filtro('Vencidas').text())).toContain('S/ 182.40')
    expect(plano(filtro('Por vencer').text())).toContain('S/ 95.50')

    await filtro('Vencidas').trigger('click')
    expect(filtro('Vencidas').attributes('aria-pressed')).toBe('true')
    expect(vista.findAll('tbody tr').map((f) => f.text())).toEqual([
      expect.stringContaining('Cable'),
    ])

    await filtro('Vencen hoy').trigger('click')
    expect(vista.find('tbody').exists()).toBe(false)
    expect(vista.text()).toContain('Hoy no vence ninguna deuda.')
    const todas = vista.findAll('button').find((b) => b.text() === 'Ver todas')!
    await todas.trigger('click')
    expect(vista.findAll('tbody tr')).toHaveLength(2)
  })

  it('a la asistente le ordena el día: lo devuelto, lo pedido y luego el resto', async () => {
    iniciarSesion('asistente')
    simularApi(JORNADA)

    const vista = await montar()

    expect(vista.get('h1').text()).toBe('Lucía, hoy te tocan 2 pagos.')
    const filas = vista.findAll('tbody tr').map((f) => f.text())
    expect(filas).toHaveLength(3)
    expect(filas[0]).toContain('Valentina devolvió tu pago: «Es de otro mes.»')
    expect(filas[1]).toContain('Valentina te pidió pagarla: «Antes del corte.»')
    expect(filas[2]).toContain('Seguro')
    expect(filas[2]).toContain('Faltan 9 días')
    expect(vista.text()).toContain('3 registros tuyos esperan a Valentina.')
    expect(vista.text()).not.toContain('Descargar PDF')
    expect(vista.get('a[aria-label="Pagar Agua de la casa"]').attributes('href')).toBe(
      '/registrar-pago?deuda=d2&cuota=1',
    )
  })
})
