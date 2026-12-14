<script setup lang="ts">
import { computed } from 'vue'

import { formatearSoles } from '@/features/reglas/importes'

import { solesCortos } from '../formato'

export interface ParteDona {
  clave: string
  etiqueta: string
  importe: number
  /** Clase de color de texto: el trazo usa currentColor. */
  color: string
  cuotas?: number
}

/**
 * El estado del dinero en una dona: cada parte es un arco proporcional a su importe y el total va
 * al centro. A un lado, cada parte con su porcentaje y su importe.
 */
const props = defineProps<{ partes: ParteDona[]; titulo: string }>()

const RADIO = 42
const CIRCUNFERENCIA = 2 * Math.PI * RADIO
const total = computed(() => props.partes.reduce((suma, p) => suma + p.importe, 0))
const porcentaje = (importe: number) =>
  total.value ? Math.round((importe / total.value) * 100) : 0

/** Cada arco empieza donde termina el anterior, desde las 12 en punto. */
const arcos = computed(() => {
  let recorrido = 0
  return props.partes
    .filter((p) => p.importe > 0)
    .map((p) => {
      const largo = total.value ? (p.importe / total.value) * CIRCUNFERENCIA : 0
      const arco = { ...p, largo, desfase: -recorrido }
      recorrido += largo
      return arco
    })
})
</script>

<template>
  <div class="flex flex-col items-center gap-6 sm:flex-row sm:items-center sm:gap-8">
    <figure class="relative m-0 size-[168px] shrink-0">
      <svg viewBox="0 0 100 100" class="size-full -rotate-90" role="img" :aria-label="titulo">
        <circle cx="50" cy="50" :r="RADIO" fill="none" stroke-width="12" class="stroke-fondo" />
        <circle
          v-for="a in arcos"
          :key="a.clave"
          cx="50"
          cy="50"
          :r="RADIO"
          fill="none"
          stroke="currentColor"
          stroke-width="12"
          :class="a.color"
          :stroke-dasharray="`${a.largo} ${CIRCUNFERENCIA - a.largo}`"
          :stroke-dashoffset="a.desfase"
        />
      </svg>
      <figcaption class="absolute inset-0 grid place-content-center text-center">
        <strong class="text-[20px] leading-none font-extrabold tracking-[-0.02em]">
          {{ solesCortos(total) }}
        </strong>
        <span class="mt-1 text-[11px] font-bold text-secundario">Total</span>
      </figcaption>
    </figure>
    <ul class="grid w-full grid-cols-2 gap-x-6 gap-y-3 sm:w-auto sm:grid-cols-1">
      <li v-for="p in partes" :key="p.clave" class="min-w-0">
        <span class="flex items-center gap-2 text-[12px] font-bold text-secundario">
          <span class="size-2.5 shrink-0 rounded-full bg-current" :class="p.color" />
          {{ p.etiqueta }}
        </span>
        <span class="mt-0.5 flex items-baseline gap-2">
          <strong class="text-[18px] leading-tight font-extrabold">
            {{ porcentaje(p.importe) }}%
          </strong>
          <span class="text-[12px] text-secundario tabular-nums">
            {{ formatearSoles(p.importe) }}
          </span>
        </span>
      </li>
    </ul>
  </div>
</template>
