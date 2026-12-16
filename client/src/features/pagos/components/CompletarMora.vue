<script setup lang="ts">
import { computed, ref, useId } from 'vue'

import { formatearFecha } from '@/features/deudas/catalogo'
import type { MoraPendiente } from '@/features/panel/types'
import { formatearSoles } from '@/features/reglas/importes'
import { ErrorApi } from '@/shared/api/http'
import BaseAviso from '@/shared/components/BaseAviso.vue'
import BaseBoton from '@/shared/components/BaseBoton.vue'
import BaseDialogo from '@/shared/components/BaseDialogo.vue'
import BaseIcono from '@/shared/components/BaseIcono.vue'

import { completarMora } from '../api/pagos'
import { aCentimos, MAXIMO_VOUCHERS, useComprobantes } from '../composables/useComprobantes'
import type { Pago } from '../types'
import ComprobanteCargado from './ComprobanteCargado.vue'

/**
 * La cuota se pagó sin toda su mora diaria: se sube el voucher de lo que faltó y se suma al pago.
 * El backend lo revisa contra la mora pendiente; aquí solo se orienta.
 */
const props = defineProps<{ mora: MoraPendiente }>()
const emit = defineEmits<{ completada: [pago: Pago]; cerrar: []; 'sesion-terminada': [] }>()

const idArchivo = useId()
const enviando = ref(false)
const fallo = ref<string | null>(null)
const { vouchers, listos, trabajando, sumaCentimos, agregar, quitar, completar } = useComprobantes(
  () => props.mora.deuda_id,
  () => props.mora.cuota,
)

const pendiente = computed(() => aCentimos(props.mora.pendiente))
const excede = computed(() => sumaCentimos.value > pendiente.value)
const puedeEnviar = computed(
  () => listos.value.length > 0 && !trabajando.value && !excede.value && !enviando.value,
)

function alElegir(evento: Event) {
  const elemento = evento.target as HTMLInputElement
  for (const archivo of Array.from(elemento.files ?? [])) {
    if (vouchers.length >= MAXIMO_VOUCHERS) break
    void agregar(archivo)
  }
  elemento.value = ''
}

async function enviar() {
  if (!puedeEnviar.value) return
  enviando.value = true
  fallo.value = null
  try {
    const pago = await completarMora(
      props.mora.pago_id,
      listos.value.map((v) => v.comprobante!.id),
    )
    emit('completada', pago)
  } catch (error) {
    if (error instanceof ErrorApi && error.codigo === 'NO_AUTENTICADO') {
      emit('sesion-terminada')
      return
    }
    fallo.value = error instanceof ErrorApi ? error.message : 'Ocurrió un error inesperado.'
  } finally {
    enviando.value = false
  }
}
</script>

<template>
  <BaseDialogo
    :abierto="true"
    titulo="Completar la mora"
    :obligatorio="enviando"
    @cerrar="emit('cerrar')"
  >
    <div class="flex flex-col gap-4 px-5 py-6 sm:px-7">
      <p class="text-[13px]">
        «{{ mora.concepto }}» se pagó el {{ formatearFecha(mora.pagado_el) }} sin toda su mora:
        faltan <strong>{{ formatearSoles(mora.pendiente) }}</strong
        >. Sube el voucher de ese pago y lo sumamos al pago de la cuota.
      </p>

      <label
        :for="idArchivo"
        class="flex min-h-[88px] cursor-pointer flex-col items-center justify-center gap-1 rounded-[12px] border border-dashed border-control bg-fondo px-4 text-center text-[13px] transition-colors hover:border-acento"
      >
        <BaseIcono nombre="documento" class="size-5 text-acento" />
        <strong>Elegir el voucher</strong>
        <span class="text-[11px] text-secundario">Foto o captura de la operación</span>
        <input
          :id="idArchivo"
          type="file"
          accept="image/*,application/pdf"
          class="sr-only"
          :disabled="enviando || vouchers.length >= MAXIMO_VOUCHERS"
          @change="alElegir"
        />
      </label>

      <ComprobanteCargado
        v-for="(voucher, indice) in vouchers"
        :key="voucher.clave"
        :voucher="voucher"
        :numero="indice + 1"
        :bloqueado="enviando"
        :importe="mora.pendiente"
        @quitar="quitar(voucher.clave)"
        @completado="(c) => completar(voucher.clave, c)"
      />

      <BaseAviso v-if="excede" tono="aviso">
        Los vouchers suman {{ formatearSoles(sumaCentimos / 100) }}, más que la mora pendiente.
        Quita el que no corresponde.
      </BaseAviso>
      <BaseAviso v-if="fallo" tono="error">{{ fallo }}</BaseAviso>

      <div class="flex flex-wrap justify-end gap-2">
        <BaseBoton variante="secundario" :deshabilitado="enviando" @click="emit('cerrar')">
          Cancelar
        </BaseBoton>
        <BaseBoton :deshabilitado="!puedeEnviar" :cargando="enviando" @click="enviar">
          Sumar al pago
        </BaseBoton>
      </div>
    </div>
  </BaseDialogo>
</template>
