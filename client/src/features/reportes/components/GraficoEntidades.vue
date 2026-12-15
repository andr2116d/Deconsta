<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { formatearSoles } from '@/features/reglas/importes'

import { claveEntidad, nombreEntidad, pendiente } from '../formato'
import type { ResumenEntidad } from '../types'

/**
 * A quién se le paga en un mes: una barra por entidad, del total que hay que pagarle, con lo
 * pagado, lo que aún está a tiempo y lo vencido en los mismos colores que las barras de cada mes.
 * Al tocar una barra se elige su entidad; al tocarla otra vez, se suelta.
 */
const props = defineProps<{ entidades: ResumenEntidad[]; elegida: string | null }>()
const emit = defineEmits<{ elegir: [clave: string | null] }>()

const mayor = computed(() => Math.max(0, ...props.entidades.map((e) => Number(e.total))))
const ancho = (e: ResumenEntidad) => (mayor.value ? (Number(e.total) / mayor.value) * 100 : 0)

const visible = ref(false)
onMounted(() => requestAnimationFrame(() => (visible.value = true)))

function elegir(e: ResumenEntidad) {
  const clave = claveEntidad(e)
  emit('elegir', clave === props.elegida ? null : clave)
}

const descripcion = (e: ResumenEntidad) =>
  `${nombreEntidad(e)}: ${formatearSoles(e.total)} en ${e.cuotas} ` +
  `${e.cuotas === 1 ? 'cuota' : 'cuotas'}, ${formatearSoles(e.pagado)} pagado y ` +
  `${formatearSoles(e.por_pagar)} por pagar` +
  (Number(e.vencido) ? `, de los que ${formatearSoles(e.vencido)} están vencidos.` : '.')
</script>

<template>
  <div v-if="entidades.length">
    <ol class="flex flex-col gap-1.5" aria-label="Entidades">
      <li v-for="e in entidades" :key="claveEntidad(e)">
        <button
          type="button"
          :aria-pressed="claveEntidad(e) === elegida"
          :aria-label="descripcion(e)"
          class="group/entidad w-full cursor-pointer rounded-[12px] px-3 py-2.5 text-left transition duration-200 outline-offset-2 focus-visible:outline-2 focus-visible:outline-acento motion-reduce:transition-none"
          :class="[
            claveEntidad(e) === elegida ? 'bg-rosa-suave ring-1 ring-acento/50' : 'hover:bg-fondo',
            elegida && claveEntidad(e) !== elegida ? 'opacity-55 hover:opacity-100' : '',
          ]"
          @click="elegir(e)"
        >
          <span class="flex items-baseline justify-between gap-3">
            <span class="flex min-w-0 items-center gap-2">
              <strong
                class="truncate text-[13px] font-extrabold"
                :class="e.clave ? '' : 'font-bold text-secundario'"
              >
                {{ nombreEntidad(e) }}
              </strong>
              <span
                v-if="e.proveedor"
                class="shrink-0 rounded-full bg-exito-fondo px-2 py-0.5 text-[10px] font-bold text-exito"
              >
                Proveedor
              </span>
            </span>
            <strong class="shrink-0 text-[13px] font-extrabold tabular-nums">
              {{ formatearSoles(e.total) }}
            </strong>
          </span>

          <span
            aria-hidden="true"
            class="mt-2 block h-3 w-full overflow-hidden rounded-full bg-fondo"
          >
            <span
              class="flex h-full overflow-hidden rounded-full transition-[width] duration-700 ease-out group-hover/entidad:brightness-110 motion-reduce:transition-none"
              :style="{ width: visible ? `${ancho(e)}%` : '0%' }"
            >
              <span class="block h-full bg-exito" :style="{ flexGrow: Number(e.pagado) }" />
              <span class="block h-full bg-acento/40" :style="{ flexGrow: pendiente(e) }" />
              <span class="block h-full bg-error" :style="{ flexGrow: Number(e.vencido) }" />
            </span>
          </span>

          <span
            aria-hidden="true"
            class="mt-1.5 flex flex-wrap gap-x-3 text-[11px] text-secundario"
          >
            <span>
              <strong class="text-exito">{{ formatearSoles(e.pagado) }}</strong> pagado
            </span>
            <span v-if="Number(e.por_pagar)">
              {{ formatearSoles(e.por_pagar) }} por pagar
              <template v-if="Number(e.vencido)">
                (<strong class="text-error">{{ formatearSoles(e.vencido) }} vencido</strong>)
              </template>
            </span>
            <span>{{ e.cuotas }} {{ e.cuotas === 1 ? 'cuota' : 'cuotas' }}</span>
            <span v-if="e.ruc">RUC {{ e.ruc }}</span>
          </span>
        </button>
      </li>
    </ol>
    <ul class="mt-4 flex flex-wrap gap-x-4 gap-y-1.5 px-3 text-[12px] text-secundario">
      <li class="flex items-center gap-1.5"><i class="size-2.5 rounded-[3px] bg-exito" />Pagado</li>
      <li class="flex items-center gap-1.5">
        <i class="size-2.5 rounded-[3px] bg-acento/40" />Por pagar a tiempo
      </li>
      <li class="flex items-center gap-1.5">
        <i class="size-2.5 rounded-[3px] bg-error" />Vencido
      </li>
      <li v-if="entidades.some((e) => e.proveedor)" class="flex items-center gap-1.5">
        <span class="rounded-full bg-exito-fondo px-2 py-0.5 text-[10px] font-bold text-exito">
          Proveedor
        </span>
        Registrado en tu lista de proveedores
      </li>
    </ul>
  </div>
  <p
    v-else
    class="rounded-[12px] border border-dashed border-borde px-6 py-10 text-center text-[13px] text-secundario"
  >
    Ninguna deuda registrada vence en este mes.
  </p>
</template>
