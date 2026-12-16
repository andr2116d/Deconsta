<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink } from 'vue-router'

import { mesDe, nombreMes } from '@/features/calendario/fechas'
import type { Categoria } from '@/features/categorias/types'
import BaseIcono from '@/shared/components/BaseIcono.vue'

import type { CuotaPanel, Resumen } from '../types'
import ListaDeudas from './ListaDeudas.vue'
import MorasPendientes from './MorasPendientes.vue'

/**
 * El resumen del gerente: la lista de lo que falta pagar, de lo vencido hace más tiempo a lo que
 * vence al final del mes.
 */
const props = defineProps<{
  resumen: Resumen
  hoy: string
  categoriaDe: (id: string | null) => Categoria | undefined
}>()
const emit = defineEmits<{ actualizar: []; 'sesion-terminada': [] }>()

const pedido = (c: CuotaPanel) =>
  c.pedido
    ? {
        texto: `Le pediste a ${c.pedido.asistente.split(' ')[0]} que la pague`,
        clase: 'text-acento',
      }
    : null

const nombre = computed(() => nombreMes(mesDe(props.hoy)).split(' ')[0] ?? '')
</script>

<template>
  <div class="flex flex-col gap-3">
    <MorasPendientes
      class="mb-3"
      :moras="resumen.moras_pendientes ?? []"
      @completada="emit('actualizar')"
      @sesion-terminada="emit('sesion-terminada')"
    />
    <ListaDeudas
      titulo="Lo que falta pagar"
      :cuotas="resumen.cuotas"
      :hoy="hoy"
      :categoria-de="categoriaDe"
      :nota="pedido"
      :vacio="`Todo lo de ${nombre.toLowerCase()} está pagado y no queda nada atrasado.`"
    />
    <RouterLink
      :to="{ name: 'pagos-por-completar' }"
      class="inline-flex items-center gap-1 self-start text-[13px] font-bold text-acento hover:underline"
    >
      Abrir Por pagar
      <BaseIcono nombre="derecha" class="size-4" />
    </RouterLink>
  </div>
</template>
