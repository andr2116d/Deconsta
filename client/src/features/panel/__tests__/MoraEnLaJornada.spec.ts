import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import ListaDeudas from '../components/ListaDeudas.vue'
import MorasPendientes from '../components/MorasPendientes.vue'
import type { CuotaPanel } from '../types'

const CUOTA: CuotaPanel = {
  deuda_id: 'd1',
  concepto: 'Útiles de oficina',
  categoria_id: null,
  cuota: 1,
  cuotas: 1,
  importe: '100.00',
  vence_el: '2026-10-18',
  lugares_pago: [],
  pedido: null,
  devuelta: null,
  registrada_en: '2026-10-02T15:30:00Z',
  entidad: 'Librería Central',
  mora_diaria: '1.00',
  mora: '3.00',
  mora_dias: 3,
  total: '103.00',
  de_proveedor: true,
}

const router = createRouter({
  history: createMemoryHistory(),
  routes: [{ path: '/:pathMatch(.*)*', name: 'registrar-pago', component: { template: '<p/>' } }],
})

describe('La mora en la jornada', () => {
  beforeEach(() => setActivePinia(createPinia()))

  it('muestra el total con la mora y, si la cobra un proveedor, Pagar ahora', async () => {
    const lista = mount(ListaDeudas, {
      props: {
        titulo: 'Lo que falta pagar',
        cuotas: [CUOTA],
        hoy: '2026-10-21',
        categoriaDe: () => undefined,
        vacio: 'Nada',
        pagaAhora: (c: CuotaPanel) => Boolean(c.de_proveedor),
      },
      global: { plugins: [router] },
    })

    const texto = lista.text().replace(/ /g, ' ')
    expect(texto).toContain('S/ 103.00')
    expect(texto).toContain('S/ 100.00 + S/ 3.00 de mora')
    expect(texto).toContain('1 % diario, 3 días')
    // Tocar la fila solo abre el pago: nunca envía dinero.
    await lista.get('tbody tr').trigger('click')
    expect(lista.emitted('pagar-ahora')).toBeUndefined()
    const boton = lista.findAll('button').find((b) => b.text().includes('Pagar ahora'))!
    await boton.trigger('click')
    expect(lista.emitted('pagar-ahora')![0]![0]).toMatchObject({ deuda_id: 'd1' })
  })

  it('lista la mora pendiente y abre el diálogo para completarla', async () => {
    const moras = mount(MorasPendientes, {
      props: {
        moras: [
          {
            pago_id: 'p1',
            deuda_id: 'd1',
            concepto: 'Útiles de oficina',
            categoria_id: null,
            cuota: 1,
            cuotas: 1,
            pendiente: '3.00',
            pagado_el: '2026-10-21',
          },
        ],
      },
      attachTo: document.body,
    })

    expect(moras.text().replace(/ /g, ' ')).toContain('Faltan S/ 3.00')
    await moras
      .findAll('button')
      .find((b) => b.text() === 'Completar')!
      .trigger('click')
    expect(document.body.textContent).toContain('Completar la mora')
    moras.unmount()
  })
})
