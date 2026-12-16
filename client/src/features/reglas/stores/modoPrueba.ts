import { defineStore } from 'pinia'
import { ref } from 'vue'

import { cambiarModoPrueba, consultarModoPrueba } from '../api/reglas'

/**
 * El modo prueba del espacio, para la franja que lo recuerda y el interruptor escondido de Mi
 * cuenta. Se consulta una vez por sesión; cambiarlo lo actualiza.
 */
export const useModoPruebaStore = defineStore('modo-prueba', () => {
  const activo = ref(false)
  const desde = ref<string | null>(null)
  let consulta: Promise<void> | null = null

  function cargar(forzar = false): Promise<void> {
    if (!consulta || forzar) {
      consulta = consultarModoPrueba()
        .then((estado) => {
          activo.value = estado.activo
          desde.value = estado.desde
        })
        .catch((error: unknown) => {
          consulta = null
          throw error
        })
    }
    return consulta
  }

  async function cambiar(valor: boolean) {
    const estado = await cambiarModoPrueba(valor)
    activo.value = estado.activo
    desde.value = estado.desde
  }

  return { activo, desde, cargar, cambiar }
})
