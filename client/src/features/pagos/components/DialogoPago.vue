<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { ErrorApi } from '@/shared/api/http'
import BaseAviso from '@/shared/components/BaseAviso.vue'
import BaseDialogo from '@/shared/components/BaseDialogo.vue'

import { consultarPago } from '../api/pagos'
import type { PagoDetalle } from '../types'
import DetallePago from './DetallePago.vue'

/** Un pago ya registrado, con sus comprobantes o la constancia del pago, para verlo. */
const props = defineProps<{ pagoId: string }>()
const emit = defineEmits<{ cerrar: []; 'sesion-terminada': [] }>()

const pago = ref<PagoDetalle | null>(null)
const fallo = ref<string | null>(null)

onMounted(async () => {
  try {
    pago.value = await consultarPago(props.pagoId)
  } catch (error) {
    if (error instanceof ErrorApi && error.codigo === 'NO_AUTENTICADO') {
      emit('sesion-terminada')
      return
    }
    fallo.value = error instanceof ErrorApi ? error.message : 'No pudimos abrir el pago.'
  }
})
</script>

<template>
  <BaseDialogo :abierto="true" titulo="Pago" ancho="amplio" @cerrar="emit('cerrar')">
    <div class="px-5 py-6 sm:px-7">
      <BaseAviso v-if="fallo" tono="error">{{ fallo }}</BaseAviso>
      <div
        v-else-if="!pago"
        aria-hidden="true"
        class="h-[240px] rounded-[14px] bg-fondo motion-safe:animate-pulse"
      />
      <DetallePago v-else :pago="pago" @sesion-terminada="emit('sesion-terminada')" />
    </div>
  </BaseDialogo>
</template>
