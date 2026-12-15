<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'

import { mesDe, nombreMes } from '@/features/calendario/fechas'
import { formatearSoles } from '@/features/reglas/importes'

import { avance, mesCorto, pendiente, solesCortos, topeRedondo } from '../formato'
import type { ResumenMes } from '../types'

/**
 * Barras apiladas de cada mes: el total que hay que pagar, con lo pagado abajo, lo que aún está a
 * tiempo encima y lo vencido arriba. Al pasar el cursor o enfocar una barra muestra sus cifras; al
 * tocarla, elige su mes. `enfocar`: el mes cuya barra recibe el foco al aparecer, para volver al
 * mismo lugar desde el detalle de un mes.
 */
const props = defineProps<{ meses: ResumenMes[]; hoy: string; enfocar?: string | null }>()
const emit = defineEmits<{ elegir: [mes: string] }>()

const LINEAS = 4
const actual = computed(() => mesDe(props.hoy))
const tope = computed(() => topeRedondo(Math.max(0, ...props.meses.map((m) => Number(m.total)))))
const guias = computed(() =>
  Array.from({ length: LINEAS + 1 }, (_, i) => (tope.value / LINEAS) * (LINEAS - i)),
)
const alto = (importe: number) => `${(importe / tope.value) * 100}%`
// El promedio de los meses con cuotas: una línea para comparar cada mes de un vistazo.
const promedio = computed(() => {
  const conCuotas = props.meses.filter((m) => m.cuotas)
  return conCuotas.length
    ? conCuotas.reduce((suma, m) => suma + Number(m.total), 0) / conCuotas.length
    : 0
})

// Las barras crecen al aparecer; con movimiento reducido, aparecen ya completas.
const visible = ref(false)
const lista = ref<HTMLOListElement | null>(null)
onMounted(async () => {
  requestAnimationFrame(() => (visible.value = true))
  if (props.enfocar) {
    await nextTick()
    lista.value?.querySelector<HTMLButtonElement>(`[data-mes="${props.enfocar}"]`)?.focus()
  }
})

// La ficha de los meses de los extremos se alinea hacia adentro para no salirse del gráfico.
function lado(indice: number) {
  if (indice < 2) return 'left-0'
  if (indice >= props.meses.length - 2) return 'right-0'
  return 'left-1/2 -translate-x-1/2'
}

const descripcion = (m: ResumenMes) =>
  `${nombreMes(m.mes)}: ${formatearSoles(m.total)} en ${m.cuotas} cuotas, ` +
  `${formatearSoles(m.pagado)} pagado y ${formatearSoles(m.por_pagar)} por pagar` +
  (Number(m.vencido) ? `, de los que ${formatearSoles(m.vencido)} están vencidos.` : '.')
</script>

<template>
  <div>
    <div class="relative h-[240px] pl-14 sm:h-[280px]">
      <!-- Líneas guía con su importe. -->
      <div aria-hidden="true" class="absolute inset-0 left-14 flex flex-col justify-between pb-7">
        <div
          v-for="(guia, i) in guias"
          :key="i"
          class="relative border-t border-dashed border-borde first:border-transparent"
          :class="i === guias.length - 1 ? 'border-solid border-tinta/20' : ''"
        >
          <span
            class="absolute -top-2 right-full mr-2 text-[10px] font-bold whitespace-nowrap text-secundario"
          >
            {{ solesCortos(guia) }}
          </span>
        </div>
      </div>

      <!-- Promedio mensual. -->
      <div
        v-if="promedio"
        aria-hidden="true"
        class="pointer-events-none absolute inset-x-0 left-14 bottom-7 top-0"
      >
        <div
          class="absolute inset-x-0 border-t-2 border-dashed border-aviso/70"
          :style="{ bottom: alto(promedio) }"
        >
          <span
            class="absolute left-1 -translate-y-full rounded-md bg-aviso-fondo px-1.5 py-0.5 text-[10px] font-bold text-aviso"
          >
            Promedio {{ solesCortos(promedio) }}
          </span>
        </div>
      </div>

      <ol
        ref="lista"
        class="relative flex h-full items-stretch gap-1 pb-7 sm:gap-2"
        aria-label="Meses"
      >
        <li
          v-for="(m, i) in meses"
          :key="m.mes"
          class="group/barra relative flex flex-1 flex-col items-center justify-end rounded-t-[10px]"
          :class="m.mes === actual ? 'bg-rosa-suave' : ''"
        >
          <span
            v-if="Number(m.total)"
            aria-hidden="true"
            class="absolute hidden text-[10px] font-extrabold whitespace-nowrap transition-opacity duration-500 sm:block"
            :class="[
              m.mes === actual ? 'text-acento' : 'text-secundario',
              visible ? 'opacity-100' : 'opacity-0',
            ]"
            :style="{ bottom: `calc(${alto(Number(m.total))} + 4px)` }"
          >
            {{ solesCortos(Number(m.total)).replace('S/ ', '') }}
          </span>
          <button
            type="button"
            :data-mes="m.mes"
            :aria-label="descripcion(m)"
            class="relative flex h-full w-full max-w-[44px] cursor-pointer flex-col justify-end rounded-t-[7px] outline-offset-4 focus-visible:outline-2 focus-visible:outline-acento"
            @click="emit('elegir', m.mes)"
          >
            <span
              class="flex w-full flex-col-reverse overflow-hidden rounded-t-[7px] transition-[height] duration-700 ease-out group-hover/barra:brightness-110 motion-reduce:transition-none"
              :style="{ height: visible ? alto(Number(m.total)) : '0%' }"
            >
              <span class="block w-full bg-exito" :style="{ flexGrow: Number(m.pagado) }" />
              <span class="block w-full bg-acento/40" :style="{ flexGrow: pendiente(m) }" />
              <span class="block w-full bg-error" :style="{ flexGrow: Number(m.vencido) }" />
            </span>
            <span
              v-if="!Number(m.total)"
              aria-hidden="true"
              class="block h-[3px] w-full rounded-full bg-borde"
            />
          </button>

          <!-- Cifras del mes al pasar el cursor o enfocar la barra. -->
          <div
            aria-hidden="true"
            class="pointer-events-none absolute z-10 w-[188px] translate-y-1 rounded-[11px] border border-borde bg-white p-3 text-[11px] opacity-0 shadow-[0_12px_32px_#30233022] transition duration-150 group-focus-within/barra:translate-y-0 group-focus-within/barra:opacity-100 group-hover/barra:translate-y-0 group-hover/barra:opacity-100 motion-reduce:transition-none"
            :class="lado(i)"
            :style="{ bottom: `min(calc(${alto(Number(m.total))} + 10px), calc(100% - 140px))` }"
          >
            <strong class="block text-[13px] font-extrabold">{{ nombreMes(m.mes) }}</strong>
            <span class="mt-1.5 flex justify-between gap-2">
              <span class="text-secundario">Total</span>
              <strong>{{ formatearSoles(m.total) }}</strong>
            </span>
            <span class="flex justify-between gap-2">
              <span class="flex items-center gap-1.5 text-secundario">
                <i class="size-2 rounded-full bg-exito" />Pagado
              </span>
              {{ formatearSoles(m.pagado) }}
            </span>
            <span class="flex justify-between gap-2">
              <span class="flex items-center gap-1.5 text-secundario">
                <i class="size-2 rounded-full bg-acento/40" />A tiempo
              </span>
              {{ formatearSoles(pendiente(m)) }}
            </span>
            <span v-if="Number(m.vencido)" class="flex justify-between gap-2 text-error">
              <span class="flex items-center gap-1.5">
                <i class="size-2 rounded-full bg-error" />Vencido
              </span>
              {{ formatearSoles(m.vencido) }}
            </span>
            <span class="mt-1.5 block text-secundario">
              {{ m.cuotas }} cuota{{ m.cuotas === 1 ? '' : 's' }}, {{ avance(m) }} % pagado
            </span>
            <span v-if="m.cuotas" class="mt-1 block font-bold text-acento">
              Toca para ver a quién se pagó
            </span>
          </div>

          <span
            aria-hidden="true"
            class="absolute top-full mt-2 text-[11px] capitalize"
            :class="m.mes === actual ? 'font-extrabold text-acento' : 'font-bold text-secundario'"
          >
            <span class="sm:hidden">{{ mesCorto(m.mes).charAt(0) }}</span>
            <span class="hidden sm:inline">{{ mesCorto(m.mes) }}</span>
          </span>
        </li>
      </ol>
    </div>

    <ul class="mt-4 flex flex-wrap gap-x-4 gap-y-1.5 text-[12px] text-secundario">
      <li class="flex items-center gap-1.5"><i class="size-2.5 rounded-[3px] bg-exito" />Pagado</li>
      <li class="flex items-center gap-1.5">
        <i class="size-2.5 rounded-[3px] bg-acento/40" />Por pagar a tiempo
      </li>
      <li class="flex items-center gap-1.5">
        <i class="size-2.5 rounded-[3px] bg-error" />Vencido
      </li>
      <li class="flex items-center gap-1.5">
        <i class="h-0 w-4 border-t-2 border-dashed border-aviso/70" />Promedio mensual
      </li>
    </ul>
  </div>
</template>
