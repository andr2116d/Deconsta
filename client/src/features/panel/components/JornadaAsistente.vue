<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink } from 'vue-router'

import { useSesionStore } from '@/features/acceso/stores/sesion'
import type { Categoria } from '@/features/categorias/types'
import { formatearSoles } from '@/features/reglas/importes'
import BaseIcono from '@/shared/components/BaseIcono.vue'

import { paraHoy } from '../cuotas'
import type { CuotaPanel, Jornada } from '../types'
import ListaDeudas from './ListaDeudas.vue'

/**
 * La jornada de la asistente: la lista de lo que falta pagar, primero lo que toca hoy (lo que el
 * gerente devolvió o le pidió, lo vencido y lo que vence hoy) y luego el resto del mes.
 */
const props = defineProps<{
  jornada: Jornada
  hoy: string
  categoriaDe: (id: string | null) => Categoria | undefined
}>()

const sesion = useSesionStore()
const gerente = computed(() => props.jornada.gerente.split(' ')[0] ?? props.jornada.gerente)
const cuotas = computed(() => {
  const { hoy, despues } = paraHoy(props.jornada.cuotas, props.hoy, sesion.usuario?.id)
  return [...hoy, ...despues]
})

function nota(c: CuotaPanel) {
  if (c.devuelta)
    return { texto: `${gerente.value} devolvió tu pago: «${c.devuelta}»`, clase: 'text-aviso' }
  if (c.pedido && c.pedido.asistente_id === sesion.usuario?.id)
    return {
      texto: c.pedido.nota
        ? `${gerente.value} te pidió pagarla: «${c.pedido.nota}»`
        : `${gerente.value} te pidió pagarla`,
      clase: 'text-acento',
    }
  return null
}
</script>

<template>
  <div class="flex flex-col gap-6">
    <ListaDeudas
      titulo="Lo que falta pagar"
      :cuotas="cuotas"
      :hoy="hoy"
      :categoria-de="categoriaDe"
      :nota="nota"
      vacio="Nada que pagar este mes. Si llega un recibo, regístralo."
    />

    <section
      class="flex flex-col gap-2 rounded-[14px] bg-white p-4 text-[13px] sm:flex-row sm:items-center sm:justify-between"
    >
      <p class="flex items-start gap-2">
        <BaseIcono nombre="escudo" class="mt-0.5 size-4 shrink-0 text-acento" />
        <span>
          <template v-if="jornada.en_manos_del_gerente">
            {{ jornada.en_manos_del_gerente }}
            {{
              jornada.en_manos_del_gerente === 1
                ? 'registro tuyo espera'
                : 'registros tuyos esperan'
            }}
            a {{ gerente }}.
          </template>
          <template v-else>Nada tuyo espera a {{ gerente }}.</template>
          <template v-if="jornada.limite">
            Lo que pase de {{ formatearSoles(jornada.limite) }} o sea de otro titular se paga cuando
            lo autorice.
          </template>
        </span>
      </p>
      <RouterLink
        :to="{ name: 'mis-registros' }"
        class="inline-flex shrink-0 items-center gap-1 font-bold text-acento hover:underline"
      >
        Ver mis registros
        <BaseIcono nombre="derecha" class="size-4" />
      </RouterLink>
    </section>
  </div>
</template>
