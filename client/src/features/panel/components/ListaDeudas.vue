<script setup lang="ts">
import { computed, ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'

import { diasEntre } from '@/features/calendario/fechas'
import InsigniaCategoria from '@/features/categorias/components/InsigniaCategoria.vue'
import type { Categoria } from '@/features/categorias/types'
import { formatearFecha } from '@/features/deudas/catalogo'
import { tasa } from '@/features/deudas/mora'
import { formatearSoles } from '@/features/reglas/importes'
import BaseIcono from '@/shared/components/BaseIcono.vue'

import { sumar, urgencia, type Urgencia } from '../cuotas'
import type { CuotaPanel } from '../types'

/**
 * Las deudas por pagar en una lista: qué es, a quién se le paga, cuánto, cuándo vence, cuántos días
 * pasaron desde que venció (o faltan), y cuándo se registró. Cada fila lleva a registrar su pago.
 * Encima, un filtro por vencimiento (vencidas, de hoy, por vencer en 7 días y el resto) que dice
 * cuánto suma cada grupo. `nota`: una línea más bajo el concepto, como el pedido o la devolución
 * de un pago.
 */
const props = defineProps<{
  titulo: string
  cuotas: CuotaPanel[]
  hoy: string
  categoriaDe: (id: string | null) => Categoria | undefined
  vacio: string
  nota?: (c: CuotaPanel) => { texto: string; clase: string } | null
  /** Las que se pagan con un botón, sin subir voucher (la asistente, si la cobra un proveedor). */
  pagaAhora?: (c: CuotaPanel) => boolean
}>()
const emit = defineEmits<{ 'pagar-ahora': [cuota: CuotaPanel] }>()

const conMora = (c: CuotaPanel) => Number(c.mora ?? 0) > 0
const totalDe = (c: CuotaPanel) => c.total ?? c.importe
/** «S/ 100.00 + S/ 3.00 de mora (1 % diario, 3 días)». */
const detalleMora = (c: CuotaPanel) =>
  `${formatearSoles(c.importe)} + ${formatearSoles(c.mora!)} de mora (${tasa(c.mora_diaria!)} diario, ${c.mora_dias} ${c.mora_dias === 1 ? 'día' : 'días'})`

const router = useRouter()

type Filtro = 'todas' | Urgencia

/** Cada filtro con sus colores: el punto, la tarjeta elegida y su importe. */
const FILTROS: {
  clave: Filtro
  etiqueta: string
  vacio: string
  punto: string
  elegida: string
  importe: string
}[] = [
  {
    clave: 'todas',
    etiqueta: 'Todas',
    vacio: '',
    punto: 'bg-acento',
    elegida: 'border-acento bg-rosa-suave ring-1 ring-acento',
    importe: 'text-acento',
  },
  {
    clave: 'vencido',
    etiqueta: 'Vencidas',
    vacio: 'Nada vencido. Todo lo que pasó su fecha ya está pagado.',
    punto: 'bg-error',
    elegida: 'border-error bg-error-fondo ring-1 ring-error',
    importe: 'text-error',
  },
  {
    clave: 'hoy',
    etiqueta: 'Vencen hoy',
    vacio: 'Hoy no vence ninguna deuda.',
    punto: 'bg-aviso',
    elegida: 'border-aviso bg-aviso-fondo ring-1 ring-aviso',
    importe: 'text-aviso',
  },
  {
    clave: 'semana',
    etiqueta: 'Por vencer',
    vacio: 'Nada vence en los próximos 7 días.',
    punto: 'bg-acento/60',
    elegida: 'border-acento bg-rosa-suave ring-1 ring-acento',
    importe: 'text-acento',
  },
  {
    clave: 'mes',
    etiqueta: 'Más adelante',
    vacio: 'Nada más vence este mes.',
    punto: 'bg-control',
    elegida: 'border-control bg-fondo ring-1 ring-control',
    importe: 'text-tinta',
  },
]
const NOTAS: Record<Filtro, string> = {
  todas: 'Lo que falta pagar',
  vencido: 'Ya pasó su fecha',
  hoy: 'Hasta el fin del día',
  semana: 'En los próximos 7 días',
  mes: 'El resto del mes',
}

const filtro = ref<Filtro>('todas')
const delFiltro = (clave: Filtro) =>
  clave === 'todas' ? props.cuotas : props.cuotas.filter((c) => urgencia(c, props.hoy) === clave)
const visibles = computed(() => delFiltro(filtro.value))
const elegido = computed(() => FILTROS.find((f) => f.clave === filtro.value) ?? FILTROS[0]!)

/** La franja a la izquierda de cada fila: roja si venció, ámbar si vence hoy. */
const FRANJAS: Partial<Record<Urgencia, string>> = {
  vencido: 'shadow-[inset_3px_0_0_var(--color-error)]',
  hoy: 'shadow-[inset_3px_0_0_var(--color-aviso)]',
}

const registro = new Intl.DateTimeFormat('es-PE', {
  day: 'numeric',
  month: 'short',
  year: 'numeric',
})
const registrada = (c: CuotaPanel) =>
  c.registrada_en ? registro.format(new Date(c.registrada_en)) : '—'

/** «Hace 3 días» si ya venció, «Vence hoy», o «Faltan 5 días». */
function dias(c: CuotaPanel) {
  const n = diasEntre(props.hoy, c.vence_el)
  if (n < 0)
    return {
      texto: `Hace ${-n} ${n === -1 ? 'día' : 'días'}`,
      clase: 'bg-error-fondo text-error',
    }
  if (n === 0) return { texto: 'Vence hoy', clase: 'bg-aviso-fondo text-aviso' }
  return { texto: `Faltan ${n} ${n === 1 ? 'día' : 'días'}`, clase: 'bg-fondo text-secundario' }
}

const pagar = (c: CuotaPanel) => ({
  name: 'registrar-pago',
  query: { deuda: c.deuda_id, cuota: c.cuota },
})
</script>

<template>
  <div class="flex flex-col gap-4">
    <div
      v-if="cuotas.length"
      role="group"
      aria-label="Filtrar por vencimiento"
      class="-mx-1 flex snap-x gap-2.5 overflow-x-auto px-1 pb-1 lg:mx-0 lg:grid lg:grid-cols-5 lg:overflow-visible lg:px-0 lg:pb-0"
    >
      <button
        v-for="f in FILTROS"
        :key="f.clave"
        type="button"
        :aria-pressed="filtro === f.clave"
        class="min-w-[156px] shrink-0 cursor-pointer snap-start rounded-[14px] border bg-white px-4 py-3.5 text-left transition duration-200 outline-offset-2 focus-visible:outline-2 focus-visible:outline-acento motion-reduce:transition-none lg:min-w-0"
        :class="[
          filtro === f.clave
            ? f.elegida
            : 'border-borde hover:-translate-y-0.5 hover:border-control hover:shadow-[0_8px_20px_#30233014]',
          delFiltro(f.clave).length ? '' : 'opacity-60',
        ]"
        @click="filtro = f.clave"
      >
        <span class="flex items-center justify-between gap-2">
          <span class="flex items-center gap-2 text-[12px] font-extrabold">
            <i aria-hidden="true" class="size-2 rounded-full" :class="f.punto" />
            {{ f.etiqueta }}
          </span>
          <span
            class="grid min-w-6 place-items-center rounded-full px-1.5 text-[11px] leading-5 font-extrabold"
            :class="filtro === f.clave ? 'bg-white' : 'bg-fondo text-secundario'"
          >
            {{ delFiltro(f.clave).length }}
          </span>
        </span>
        <strong
          class="mt-2 block text-[19px] leading-none font-extrabold tracking-[-0.02em] tabular-nums"
          :class="delFiltro(f.clave).length ? f.importe : 'text-secundario'"
        >
          {{ formatearSoles(sumar(delFiltro(f.clave))) }}
        </strong>
        <span class="mt-1 block text-[11px] text-secundario">{{ NOTAS[f.clave] }}</span>
      </button>
    </div>

    <section
      aria-labelledby="titulo-lista-deudas"
      class="overflow-hidden rounded-[16px] border border-borde bg-white"
    >
      <div class="flex flex-wrap items-baseline justify-between gap-2 px-5 pt-5 pb-3 sm:px-6">
        <h2 id="titulo-lista-deudas" class="flex items-center gap-2 text-[17px] font-extrabold">
          <BaseIcono nombre="lista" class="size-4 text-acento" />
          {{ titulo }}
          <span
            v-if="filtro !== 'todas'"
            class="rounded-full bg-fondo px-2.5 py-0.5 text-[12px] font-bold text-secundario"
          >
            {{ elegido.etiqueta }}
          </span>
        </h2>
        <span v-if="visibles.length" class="text-[13px] font-extrabold text-secundario">
          {{ visibles.length }} {{ visibles.length === 1 ? 'deuda' : 'deudas' }},
          {{ formatearSoles(sumar(visibles)) }}
        </span>
      </div>

      <table v-if="visibles.length" class="w-full border-collapse text-left text-[13px]">
        <thead class="hidden bg-fondo text-[11px] text-secundario lg:table-header-group">
          <tr>
            <th scope="col" class="py-2.5 pr-3 pl-5 font-bold">Deuda</th>
            <th scope="col" class="px-3 py-2.5 font-bold">A quién se paga</th>
            <th scope="col" class="px-3 py-2.5 font-bold">Vence</th>
            <th scope="col" class="px-3 py-2.5 font-bold">Días</th>
            <th scope="col" class="px-3 py-2.5 font-bold">Registrada</th>
            <th scope="col" class="px-3 py-2.5 text-right font-bold">Importe</th>
            <th scope="col" class="py-2.5 pr-5 pl-2"><span class="sr-only">Pagar</span></th>
          </tr>
        </thead>
        <tbody class="divide-y divide-borde">
          <tr
            v-for="c in visibles"
            :key="`${c.deuda_id}-${c.cuota}`"
            :class="FRANJAS[urgencia(c, hoy)]"
            class="group grid cursor-pointer grid-cols-[auto_1fr_auto] items-center gap-x-3 gap-y-1.5 px-5 py-3.5 transition-colors hover:bg-rosa-suave lg:table-row lg:p-0"
            @click="pagaAhora?.(c) ? emit('pagar-ahora', c) : router.push(pagar(c))"
          >
            <td class="row-span-4 self-start lg:hidden">
              <InsigniaCategoria
                :icono="categoriaDe(c.categoria_id)?.icono ?? 'etiqueta'"
                :color="categoriaDe(c.categoria_id)?.color ?? 'ciruela'"
                tamano="pequeno"
              />
            </td>
            <td class="min-w-0 lg:py-3 lg:pr-3 lg:pl-5">
              <span class="flex items-center gap-3">
                <InsigniaCategoria
                  class="hidden lg:grid"
                  :icono="categoriaDe(c.categoria_id)?.icono ?? 'etiqueta'"
                  :color="categoriaDe(c.categoria_id)?.color ?? 'ciruela'"
                  tamano="pequeno"
                />
                <span class="min-w-0">
                  <strong
                    class="block truncate text-[14px] font-bold lg:max-w-[220px] xl:max-w-[300px]"
                    :title="c.concepto"
                  >
                    {{ c.concepto }}
                  </strong>
                  <small v-if="c.cuotas > 1" class="block text-[11px] text-secundario">
                    Cuota {{ c.cuota }} de {{ c.cuotas }}
                  </small>
                  <small
                    v-if="nota?.(c)"
                    class="block text-[11px] font-bold"
                    :class="nota(c)?.clase"
                  >
                    {{ nota(c)?.texto }}
                  </small>
                </span>
              </span>
            </td>
            <td class="text-right text-[15px] font-extrabold tabular-nums lg:hidden">
              <span :class="conMora(c) ? 'text-error' : ''">{{ formatearSoles(totalDe(c)) }}</span>
              <small v-if="conMora(c)" class="block text-[11px] font-bold text-error">
                con {{ formatearSoles(c.mora!) }} de mora
              </small>
            </td>
            <td class="col-span-2 text-[12px] text-secundario lg:px-3 lg:py-3 lg:text-[13px]">
              <span class="lg:hidden">Se paga a </span>
              <span
                class="lg:line-clamp-2 lg:max-w-[180px] xl:max-w-[220px]"
                :class="c.entidad ? 'text-tinta' : ''"
                :title="c.entidad ?? undefined"
              >
                {{ c.entidad ?? 'Sin dato' }}
              </span>
            </td>
            <td
              class="col-span-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-[12px] text-secundario lg:table-cell lg:px-3 lg:py-3 lg:text-[13px] lg:text-tinta"
            >
              <span class="lg:hidden">Vence el</span>
              <span class="whitespace-nowrap">{{ formatearFecha(c.vence_el) }}</span>
              <span
                class="rounded-full px-2 py-0.5 text-[11px] font-bold whitespace-nowrap lg:hidden"
                :class="dias(c).clase"
              >
                {{ dias(c).texto }}
              </span>
            </td>
            <td class="hidden lg:table-cell lg:px-3 lg:py-3">
              <span
                class="rounded-full px-2.5 py-1 text-[11px] font-bold whitespace-nowrap"
                :class="dias(c).clase"
              >
                {{ dias(c).texto }}
              </span>
            </td>
            <td class="col-span-2 text-[12px] text-secundario lg:px-3 lg:py-3 lg:whitespace-nowrap">
              <span class="lg:hidden">Registrada el </span>{{ registrada(c) }}
            </td>
            <td
              class="hidden text-right text-[14px] font-extrabold whitespace-nowrap tabular-nums lg:table-cell lg:px-3 lg:py-3"
              :title="conMora(c) ? detalleMora(c) : undefined"
            >
              <span :class="conMora(c) ? 'text-error' : ''">{{ formatearSoles(totalDe(c)) }}</span>
              <small v-if="conMora(c)" class="block text-[11px] font-bold text-error">
                {{ formatearSoles(c.importe) }} + {{ formatearSoles(c.mora!) }} de mora
              </small>
            </td>
            <td class="col-span-3 lg:py-3 lg:pr-5 lg:pl-2 lg:text-right">
              <p v-if="conMora(c)" class="mb-2 text-[11px] text-error lg:hidden">
                {{ detalleMora(c) }}
              </p>
              <button
                v-if="pagaAhora?.(c)"
                type="button"
                :aria-label="`Pagar ahora ${c.concepto}`"
                class="inline-flex min-h-9 cursor-pointer items-center gap-1.5 rounded-[9px] bg-acento px-3 text-[12px] font-bold whitespace-nowrap text-white transition hover:bg-acento-hover motion-reduce:transition-none"
                @click.stop="emit('pagar-ahora', c)"
              >
                <BaseIcono nombre="billetera" class="size-3.5" />
                Pagar ahora
              </button>
              <RouterLink
                v-else
                :to="pagar(c)"
                :aria-label="`Pagar ${c.concepto}`"
                title="Pagar"
                class="inline-flex min-h-9 items-center gap-1.5 rounded-[9px] bg-acento px-3 text-[12px] font-bold text-white transition hover:bg-acento-hover lg:size-9 lg:justify-center lg:rounded-full lg:px-0 lg:group-hover:scale-110 motion-reduce:transition-none"
                @click.stop
              >
                <span class="lg:sr-only">Pagar</span>
                <BaseIcono nombre="derecha" class="size-3.5 lg:size-4" />
              </RouterLink>
            </td>
          </tr>
        </tbody>
      </table>

      <div
        v-else
        class="flex flex-col items-center gap-3 border-t border-borde px-6 py-12 text-center"
      >
        <span
          aria-hidden="true"
          class="grid size-12 place-items-center rounded-[14px] bg-exito-fondo text-exito"
        >
          <BaseIcono nombre="check" class="size-6" />
        </span>
        <p class="max-w-[44ch] text-[14px] font-bold">
          {{ cuotas.length ? elegido.vacio : vacio }}
        </p>
        <button
          v-if="cuotas.length"
          type="button"
          class="cursor-pointer text-[13px] font-bold text-acento hover:underline"
          @click="filtro = 'todas'"
        >
          Ver todas
        </button>
      </div>
    </section>
  </div>
</template>
