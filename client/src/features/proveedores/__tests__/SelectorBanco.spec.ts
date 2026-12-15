import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import SelectorBanco from '../components/SelectorBanco.vue'

describe('SelectorBanco', () => {
  it('elige el banco de la lista de entidades del Perú', async () => {
    const envoltorio = mount(SelectorBanco, { props: { modelValue: '' } })
    const grupos = envoltorio.findAll('optgroup').map((g) => g.attributes('label'))
    expect(grupos).toEqual(['Bancos', 'Cajas municipales', 'Financieras'])

    await envoltorio.find('select').setValue('Interbank')

    expect(envoltorio.emitted('update:modelValue')).toEqual([['Interbank']])
    expect(envoltorio.find('input').exists()).toBe(false)
  })

  it('«Otra entidad» deja escribirla', async () => {
    const envoltorio = mount(SelectorBanco, { props: { modelValue: 'BCP' } })

    await envoltorio.find('select').setValue('__otra__')

    expect(envoltorio.emitted('update:modelValue')).toEqual([['']])
    expect(envoltorio.find('input').exists()).toBe(true)
  })

  it('una entidad guardada que no está en la lista se muestra como otra', () => {
    const envoltorio = mount(SelectorBanco, { props: { modelValue: 'Caja Rural Los Andes' } })

    expect((envoltorio.find('select').element as HTMLSelectElement).value).toBe('__otra__')
    expect((envoltorio.find('input').element as HTMLInputElement).value).toBe(
      'Caja Rural Los Andes',
    )
  })
})
