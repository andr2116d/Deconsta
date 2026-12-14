<script setup lang="ts">
import { computed } from 'vue'

import { mesDe, nombreMes, numeroDia, sumarDias, sumarMeses } from '@/features/calendario/fechas'
import { formatearSoles } from '@/features/reglas/importes'

import { cuandoCorto, urgencia } from '../cuotas'
import type { CuotaPanel } from '../types'

/**
 * El mes como una regla: cada día es una marca, hoy está señalado y cada cuota que falta pagar es
 * un punto en el día en que vence. El tamaño dice cuánto pesa; el color, cuánto apura. Lo de meses
 * anteriores que sigue sin pagarse se junta en «Antes», a la izquierda.
 */
const props = defineProps<{ cuotas: CuotaPanel[]; hoy: string }>()

const MENOR = 10
const MAYOR = 26

const mes = computed(() => mesDe(props.hoy))
const dias = computed(() => numeroDia(sumarDias(`${sumarMeses(mes.value, 1)}-01`, -1)))
const diaHoy = computed(() => numeroDia(props.hoy))

const mayor = computed(() => Math.max(...props.cuotas.map((c) => Number(c.importe)), 1))
const tamano = (importe: string) =>
  Math.round(MENOR + (MAYOR - MENOR) * Math.sqrt(Number(importe) / mayor.value))

/** Dónde cae un día en la regla, en porcentaje del ancho. */
const posicion = (dia: number) => ((dia - 1) / Math.max(dias.value - 1, 1)) * 100

interface Punto {
  cuota: CuotaPanel
  tamano: number
  abajo: number
}

/** Las cuotas de cada día, apiladas de la más pesada (abajo) a la más liviana. */
function apilar(cuotas: CuotaPanel[]): Punto[] {
  let abajo = 0
  return [...cuotas]
    .sort((a, b) => Number(b.importe) - Number(a.importe))
    .map((cuota) => {
      const punto = { cuota, tamano: tamano(cuota.importe), abajo }
      abajo += punto.tamano + 3
      return punto
    })
}

const antes = computed(() => apilar(props.cuotas.filter((c) => mesDe(c.vence_el) < mes.value)))
const porDia = computed(() => {
  const grupos = new Map<number, CuotaPanel[]>()
  for (const c of props.cuotas.filter((c) => mesDe(c.vence_el) === mes.value)) {
    const dia = numeroDia(c.vence_el)
    grupos.set(dia, [...(grupos.get(dia) ?? []), c])
  }
  return [...grupos].map(([dia, cuotas]) => ({ dia, puntos: apilar(cuotas) }))
})
const alto = computed(() =>
  Math.max(
    56,
    ...[antes.value, ...porDia.value.map((d) => d.puntos)].map((p) =>
      p.reduce((total, punto) => total + punto.tamano + 3, 0),
    ),
  ),
)

const COLOR = {
  vencido: 'bg-error border-error',
  hoy: 'bg-aviso border-aviso',
  semana: 'bg-white border-acento',
  mes: 'bg-white border-control',
} as const
const clase = (c: CuotaPanel) => COLOR[urgencia(c, props.hoy)]
const descripcion = (c: CuotaPanel) =>
  `${c.concepto}: ${formatearSoles(c.importe)}, ${cuandoCorto(c.vence_el, props.hoy)}`

const nombre = computed(() => nombreMes(mes.value).split(' ')[0])
</script>

<template>
  <figure class="m-0">
    <figcaption class="sr-only">
      Lo que falta pagar en {{ nombre }}, día por día:
      <ul>
        <li v-for="c in cuotas" :key="`${c.deuda_id}-${c.cuota}`">{{ descripcion(c) }}</li>
      </ul>
    </figcaption>
    <div aria-hidden="true" class="flex items-end gap-3">
      <div v-if="antes.length" class="flex w-12 shrink-0 flex-col items-center">
        <div class="relative w-full" :style="{ height: `${alto}px` }">
          <span
            v-for="p in antes"
            :key="`${p.cuota.deuda_id}-${p.cuota.cuota}`"
            :title="descripcion(p.cuota)"
            class="absolute left-1/2 -translate-x-1/2 rounded-full border-2 bg-error border-error"
            :style="{ width: `${p.tamano}px`, height: `${p.tamano}px`, bottom: `${p.abajo}px` }"
          />
        </div>
        <div class="mt-2 h-px w-full bg-error/40" />
        <span class="mt-2 text-[11px] font-bold text-error">Antes</span>
      </div>

      <div class="min-w-0 flex-1">
        <div class="relative" :style="{ height: `${alto}px` }">
          <!-- Lo que ya pasó del mes. -->
          <div
            class="absolute inset-y-0 left-0 rounded-l-[6px] bg-fondo"
            :style="{ width: `${posicion(diaHoy)}%` }"
          />
          <div
            class="absolute inset-y-0 w-0.5 -translate-x-1/2 bg-acento"
            :style="{ left: `${posicion(diaHoy)}%` }"
          />
          <template v-for="d in porDia" :key="d.dia">
            <span
              v-for="p in d.puntos"
              :key="`${p.cuota.deuda_id}-${p.cuota.cuota}`"
              :title="descripcion(p.cuota)"
              class="absolute -translate-x-1/2 rounded-full border-2"
              :class="clase(p.cuota)"
              :style="{
                left: `${posicion(d.dia)}%`,
                width: `${p.tamano}px`,
                height: `${p.tamano}px`,
                bottom: `${p.abajo}px`,
              }"
            />
          </template>
        </div>
        <div class="relative mt-2 h-2">
          <span
            v-for="dia in dias"
            :key="dia"
            class="absolute top-0 w-px -translate-x-1/2"
            :class="dia === diaHoy ? 'h-2 bg-acento' : 'h-1.5 bg-borde'"
            :style="{ left: `${posicion(dia)}%` }"
          />
        </div>
        <div class="relative mt-1 h-4 text-[11px] text-secundario">
          <span class="absolute left-0">1</span>
          <span
            class="absolute -translate-x-1/2 rounded-full bg-acento px-1.5 font-bold text-white"
            :style="{ left: `${posicion(diaHoy)}%` }"
          >
            Hoy {{ diaHoy }}
          </span>
          <span class="absolute right-0">{{ dias }}</span>
        </div>
      </div>
    </div>
    <p aria-hidden="true" class="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-secundario">
      <span class="flex items-center gap-1.5"
        ><span class="size-2.5 rounded-full bg-error" />Vencido</span
      >
      <span class="flex items-center gap-1.5"
        ><span class="size-2.5 rounded-full bg-aviso" />Vence hoy</span
      >
      <span class="flex items-center gap-1.5">
        <span class="size-2.5 rounded-full border-2 border-acento bg-white" />Esta semana
      </span>
      <span class="flex items-center gap-1.5">
        <span class="size-2.5 rounded-full border-2 border-control bg-white" />Más adelante
      </span>
      <span>El tamaño del punto es el importe.</span>
    </p>
  </figure>
</template>
