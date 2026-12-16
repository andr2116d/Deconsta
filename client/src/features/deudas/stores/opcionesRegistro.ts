import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { consultarOpcionesRegistro } from '../api/deudas'
import type { OpcionesRegistro } from '../types'

/**
 * Cómo se registra una deuda en el espacio: si el registro es simple (foto opcional, lo mínimo y
 * nada espera autorización), si se puede pagar desde el celular y los proveedores a elegir. La
 * usan el registro y el menú, que oculta «Por autorizar» cuando nada espera autorización.
 */
export const useOpcionesRegistroStore = defineStore('opciones-registro', () => {
  const opciones = ref<OpcionesRegistro | null>(null)
  let pendiente: Promise<void> | null = null

  const simple = computed(() => Boolean(opciones.value?.simple))

  /** Con `forzar`, vuelve a leerlas (los proveedores pueden haber cambiado). */
  function cargar(forzar = false): Promise<void> {
    if (pendiente && !forzar) return pendiente
    pendiente = consultarOpcionesRegistro()
      .then((leidas) => {
        opciones.value = leidas
      })
      .catch(() => {
        pendiente = null
      })
    return pendiente
  }

  return { opciones, simple, cargar }
})
