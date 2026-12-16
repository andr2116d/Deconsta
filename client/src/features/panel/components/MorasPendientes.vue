<script setup lang="ts">
import { ref } from 'vue'

import { formatearFecha } from '@/features/deudas/catalogo'
import CompletarMora from '@/features/pagos/components/CompletarMora.vue'
import { formatearSoles } from '@/features/reglas/importes'
import BaseIcono from '@/shared/components/BaseIcono.vue'

import type { MoraPendiente } from '../types'

/**
 * Las cuotas que se pagaron sin toda su mora diaria. Cada una se completa con otro voucher; el
 * total de lo que falta va arriba.
 */
const props = defineProps<{ moras: MoraPendiente[] }>()
const emit = defineEmits<{ completada: []; 'sesion-terminada': [] }>()

const abierta = ref<MoraPendiente | null>(null)
const total = () => props.moras.reduce((suma, m) => suma + Number(m.pendiente), 0)

function alCompletar() {
  abierta.value = null
  emit('completada')
}
</script>

<template>
  <section
    v-if="moras.length"
    aria-labelledby="titulo-moras-pendientes"
    class="overflow-hidden rounded-[16px] border border-aviso/40 bg-aviso-fondo"
  >
    <div class="flex flex-wrap items-baseline justify-between gap-2 px-5 pt-5 pb-3 sm:px-6">
      <h2 id="titulo-moras-pendientes" class="flex items-center gap-2 text-[17px] font-extrabold">
        <BaseIcono nombre="alerta" class="size-4 text-aviso" />
        Mora pendiente
      </h2>
      <span class="text-[13px] font-extrabold text-aviso">
        Faltan {{ formatearSoles(total()) }}
      </span>
    </div>
    <p class="px-5 pb-3 text-[12px] text-secundario sm:px-6">
      Se pagaron tarde y sin toda su mora diaria. Sube el voucher de lo que faltó para dejarlas
      completas.
    </p>
    <ul class="divide-y divide-aviso/20 border-t border-aviso/20 bg-white">
      <li
        v-for="m in moras"
        :key="m.pago_id"
        class="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5 sm:px-6"
      >
        <span class="min-w-0">
          <strong class="block truncate text-[14px]">{{ m.concepto }}</strong>
          <small class="text-[11px] text-secundario">
            <template v-if="m.cuotas > 1">Cuota {{ m.cuota }} de {{ m.cuotas }} · </template>
            Pagada el {{ formatearFecha(m.pagado_el) }}
          </small>
        </span>
        <span class="flex items-center gap-3">
          <strong class="text-[14px] text-aviso tabular-nums">
            {{ formatearSoles(m.pendiente) }}
          </strong>
          <button
            type="button"
            class="inline-flex min-h-9 cursor-pointer items-center gap-1.5 rounded-[9px] bg-acento px-3 text-[12px] font-bold text-white transition hover:bg-acento-hover motion-reduce:transition-none"
            @click="abierta = m"
          >
            Completar
          </button>
        </span>
      </li>
    </ul>
    <CompletarMora
      v-if="abierta"
      :key="abierta.pago_id"
      :mora="abierta"
      @completada="alCompletar"
      @cerrar="abierta = null"
      @sesion-terminada="emit('sesion-terminada')"
    />
  </section>
</template>
