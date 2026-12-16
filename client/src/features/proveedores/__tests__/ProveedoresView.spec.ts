import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import type { ProveedorResumen } from '../types'

const LISTA: ProveedorResumen[] = [
  {
    id: 'p1',
    nombre: 'Hidrandina',
    razon_social: 'Hidrandina S.A.',
    ruc: '20132023540',
    billetera: { tipo: 'yape', numero: '•••• 4321' },
    cuenta: { banco: 'BCP', numero: '•••• 7012' },
    archivado: false,
  },
  {
    id: 'p2',
    nombre: 'Ferretería Sol',
    razon_social: 'Ferretería Sol E.I.R.L.',
    ruc: '20100047218',
    billetera: null,
    cuenta: null,
    archivado: false,
  },
]

const listar = vi.fn<(archivados?: boolean) => Promise<typeof LISTA>>(async () => LISTA)
vi.mock('../api/proveedores', () => ({ listarProveedores: (a?: boolean) => listar(a) }))

async function montar() {
  const { default: ProveedoresView } = await import('../views/ProveedoresView.vue')
  const vacia = { template: '<p />' }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', name: 'proveedores', component: ProveedoresView },
      ...['proveedor', 'registrar-proveedor', 'inicio-sesion'].map((name) => ({
        path: `/${name}/:id?`,
        name,
        component: vacia,
      })),
    ],
  })
  await router.push('/')
  const vista = mount({ template: '<RouterView />' }, { global: { plugins: [router] } })
  await flushPromises()
  return vista
}

describe('ProveedoresView', () => {
  beforeEach(() => setActivePinia(createPinia()))

  it('lista los proveedores con sus medios de pago ocultos y los busca', async () => {
    const vista = await montar()

    expect(vista.text()).toContain('2 proveedores activos')
    expect(vista.text()).toContain('Yape •••• 4321')
    expect(vista.text()).toContain('BCP •••• 7012')
    expect(vista.text()).toContain('Sin medio de pago')

    await vista.get('input[type="search"]').setValue('2010004')
    expect(vista.findAll('ul > li a')).toHaveLength(1)
    expect(vista.text()).toContain('Ferretería Sol')
  })

  it('pide también los archivados al marcarlo', async () => {
    const vista = await montar()
    await vista.get('input[type="checkbox"]').setValue(true)
    await flushPromises()
    expect(listar).toHaveBeenLastCalledWith(true)
  })
})
