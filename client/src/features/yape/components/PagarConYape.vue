<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'

import { consultarComprobante, descargarComprobante } from '@/features/pagos/api/pagos'
import type { Comprobante, Pago } from '@/features/pagos/types'
import { BILLETERAS } from '@/features/proveedores/formato'
import { formatearSoles } from '@/features/reglas/importes'
import { ErrorApi } from '@/shared/api/http'
import BaseAviso from '@/shared/components/BaseAviso.vue'
import BaseBoton from '@/shared/components/BaseBoton.vue'
import BaseDialogo from '@/shared/components/BaseDialogo.vue'
import BaseIcono from '@/shared/components/BaseIcono.vue'

import {
  consultarDestino,
  consultarYapeo,
  descargarCaptura,
  iniciarYapeo,
  registrarPagoYapeo,
} from '../api/yape'
import type { DestinoYape, MedioPago, PasoYapeo, Yapeo } from '../types'

/**
 * La asistente paga la cuota sin tocar el celular. Solo aparece si la deuda la cobra un proveedor
 * registrado con Yape, Plin o una cuenta del BCP en soles, y Pagar con el celular está habilitado
 * en esta PC. Se paga con la billetera del proveedor (Yape con la app de Yape; Plin desde BBVA) o
 * por transferencia a su cuenta desde la cuenta del BCP del gerente, según lo que él configuró. El
 * pago corre en el celular del gerente; al terminar, su constancia ya es el voucher de la cuota: se
 * espera su revisión y el pago se registra confirmado.
 */
/** Con `inmediato` (registrar y pagar en un solo paso), el pago empieza solo si el destino está
 * listo, sin esperar a que se toque «Pagar». */
/** Con `soloDialogo` (desde la jornada) no se muestra la tarjeta: solo el diálogo del pago. */
const props = defineProps<{
  deudaId: string
  cuota?: number
  inmediato?: boolean
  soloDialogo?: boolean
}>()
const emit = defineEmits<{ pagado: [pago: Pago]; cerrado: []; 'no-disponible': [motivo: string] }>()

type Etapa = Exclude<PasoYapeo, 'fallido'> | 'verificando' | 'registrando' | 'pagado'

const INTERVALO_MS = 1000
const ESPERA_YAPEO_MS = 240_000
const ESPERA_REVISION_MS = 180_000

const destino = ref<DestinoYape | null>(null)
const revisando = ref(false)
const abierto = ref(false)
const etapa = ref<Etapa>('abriendo')
const yapeo = ref<Yapeo | null>(null)
const comprobante = ref<Comprobante | null>(null)
const pago = ref<Pago | null>(null)
const error = ref<string | null>(null)
const vista = ref<string | null>(null)
/** El yapeo se detuvo en el celular: `etapa` queda en el paso donde se detuvo. */
const fallo = ref(false)
const ocupado = ref(false)
let vigente = true

const espera = (ms: number) => new Promise((resolver) => setTimeout(resolver, ms))

/** La app del gerente en la que se ven los movimientos de cada medio. */
const APPS: Record<MedioPago, string> = { yape: 'Yape', plin: 'BBVA', bcp: 'el BCP' }
const MEDIOS: Record<MedioPago, string> = { ...BILLETERAS, bcp: 'transferencia BCP' }

const listo = computed(() => Boolean(destino.value?.conectado && destino.value.configurado))
const trabajando = computed(() => abierto.value && ocupado.value)
const enDuda = computed(() => yapeo.value?.envio === 'en_duda')
const sinEnviar = computed(() => fallo.value && yapeo.value?.envio === 'no')
const enviado = computed(() => yapeo.value?.envio === 'si')
/** El dinero salió y la constancia está, pero el pago no llegó a registrarse. */
const porRegistrar = computed(
  () => !ocupado.value && !pago.value && Boolean(yapeo.value?.comprobante_id) && !fallo.value,
)
/** «Yape», «Plin» o «transferencia BCP»: con lo que se paga. */
const medio = computed(() => MEDIOS[destino.value?.billetera ?? 'yape'])
const transferencia = computed(() => destino.value?.billetera === 'bcp')
const operacion = computed(
  () => yapeo.value?.operacion ?? comprobante.value?.lectura?.numero_operacion ?? null,
)

async function revisar() {
  revisando.value = true
  try {
    destino.value = await consultarDestino(props.deudaId, props.cuota)
  } catch {
    // Sin proveedor con Yape o Plin, deshabilitado o sin permiso: no se ofrece.
    destino.value = null
  } finally {
    revisando.value = false
  }
}

function mensajeDe(causa: unknown) {
  return causa instanceof ErrorApi ? causa.message : 'Ocurrió un error inesperado.'
}

const pasajero = (causa: unknown) =>
  causa instanceof ErrorApi && (causa.estado === 0 || causa.estado >= 500)

async function seguirYapeo(id: string): Promise<Yapeo | null> {
  const inicio = Date.now()
  while (vigente && Date.now() - inicio < ESPERA_YAPEO_MS) {
    await espera(INTERVALO_MS)
    try {
      yapeo.value = await consultarYapeo(id)
    } catch (causa) {
      if (pasajero(causa)) continue
      throw causa
    }
    if (yapeo.value.paso === 'fallido') {
      fallo.value = true
      return yapeo.value
    }
    etapa.value = yapeo.value.paso
    if (yapeo.value.paso === 'listo') return yapeo.value
  }
  return null
}

/** Espera a que la revisión del voucher termine; el pago se registra igual si no lo acepta. */
async function esperarRevision(id: string) {
  const inicio = Date.now()
  while (vigente && Date.now() - inicio < ESPERA_REVISION_MS) {
    try {
      comprobante.value = await consultarComprobante(id)
      if (comprobante.value.estado !== 'analizando') return
    } catch (causa) {
      if (!pasajero(causa)) throw causa
    }
    await espera(INTERVALO_MS * 1.5)
  }
}

async function mostrarComprobante(id: string) {
  try {
    const archivo = await descargarComprobante(id)
    if (vigente) vista.value = URL.createObjectURL(archivo)
  } catch {
    // La imagen es un extra: el pago ya quedó registrado.
  }
}

async function registrar() {
  const actual = yapeo.value
  if (!actual?.comprobante_id) return
  error.value = null
  etapa.value = 'registrando'
  ocupado.value = true
  try {
    pago.value = await registrarPagoYapeo(actual.id)
    etapa.value = 'pagado'
    await mostrarComprobante(actual.comprobante_id)
  } catch (causa) {
    etapa.value = 'verificando'
    error.value = mensajeDe(causa)
  } finally {
    ocupado.value = false
  }
}

async function pagar() {
  if (!destino.value) return
  abierto.value = true
  etapa.value = 'abriendo'
  yapeo.value = null
  comprobante.value = null
  pago.value = null
  error.value = null
  fallo.value = false
  ocupado.value = true
  try {
    yapeo.value = await iniciarYapeo(destino.value.deuda_id, destino.value.cuota)
    const final = await seguirYapeo(yapeo.value.id)
    if (!final) {
      if (vigente) {
        const app = APPS[destino.value?.billetera ?? 'yape']
        error.value = `Tu pago está tardando más de lo normal. No lo vuelvas a intentar todavía: pídele a tu gerente que revise sus movimientos en ${app}.`
      }
      return
    }
    if (fallo.value || !final.comprobante_id) return
    etapa.value = 'verificando'
    await esperarRevision(final.comprobante_id)
    await registrar()
  } catch (causa) {
    error.value = mensajeDe(causa)
  } finally {
    ocupado.value = false
  }
}

async function bajarCaptura() {
  if (!yapeo.value) return
  try {
    const archivo = await descargarCaptura(yapeo.value.id)
    const enlace = document.createElement('a')
    enlace.href = URL.createObjectURL(archivo)
    const extension = { 'image/jpeg': 'jpg', 'application/pdf': 'pdf' }[archivo.type] ?? 'png'
    enlace.download = `constancia-${yapeo.value.billetera}.${extension}`
    enlace.click()
    URL.revokeObjectURL(enlace.href)
  } catch (causa) {
    error.value = mensajeDe(causa)
  }
}

function cerrar() {
  if (trabajando.value) return
  abierto.value = false
  if (pago.value) {
    // Después de ver la constancia: quien lo usa puede pasar a otra pantalla.
    emit('pagado', pago.value)
    destino.value = null
  } else if (sinEnviar.value) {
    void revisar()
  }
  emit('cerrado')
}

onMounted(async () => {
  await revisar()
  if (props.inmediato && listo.value) void pagar()
  else if (props.soloDialogo)
    emit(
      'no-disponible',
      !destino.value
        ? 'Esta deuda no se puede pagar con un botón: sube el voucher del pago.'
        : !destino.value.conectado
          ? 'El servicio de pagos no está disponible ahora. Inténtalo en un momento o sube el voucher.'
          : 'Tu gerente aún no configuró cómo pagar a este proveedor. Sube el voucher del pago.',
    )
})
onBeforeUnmount(() => {
  vigente = false
  if (vista.value) URL.revokeObjectURL(vista.value)
})
</script>

<template>
  <section
    v-if="destino && !soloDialogo"
    class="mb-6 rounded-xl border border-borde bg-white p-4 text-left"
    aria-labelledby="titulo-yape"
  >
    <div class="flex items-start gap-3">
      <span
        aria-hidden="true"
        class="grid size-10 shrink-0 place-items-center rounded-full bg-rosa text-ciruela"
      >
        <BaseIcono nombre="billetera" class="size-5" />
      </span>
      <div class="min-w-0 flex-1">
        <h2 id="titulo-yape" class="text-[14px] font-extrabold">Pagar con {{ medio }}</h2>
        <p v-if="transferencia" class="text-[12px] text-secundario">
          {{ destino.proveedor }} tiene cuenta en el BCP ({{ destino.numero }}). Deconsta le
          transfiere {{ formatearSoles(destino.importe) }} desde la cuenta del BCP de tu gerente,
          después de comprobar que la cuenta está a nombre del proveedor, y registra el pago con su
          constancia.
        </p>
        <p v-else class="text-[12px] text-secundario">
          {{ destino.proveedor }} tiene {{ medio }} ({{ destino.numero }}). Deconsta paga
          {{ formatearSoles(destino.importe) }} con el {{ medio }} de tu gerente y registra el pago
          con su constancia.
        </p>
        <p v-if="!destino.configurado" class="mt-2 text-[12px] font-bold text-aviso">
          {{
            transferencia
              ? 'Tu gerente aún no registró su cuenta del BCP en soles con su clave de internet.'
              : `Tu gerente aún no registró su ${medio} con su clave.`
          }}
        </p>
        <p v-else-if="!destino.conectado" class="mt-2 text-[12px] font-bold text-aviso">
          El servicio de pagos no está disponible en este momento. Inténtalo más tarde.
        </p>
      </div>
    </div>
    <div class="mt-3 flex flex-wrap justify-end gap-2">
      <BaseBoton v-if="!listo" variante="secundario" :cargando="revisando" @click="revisar">
        Volver a revisar
      </BaseBoton>
      <BaseBoton :deshabilitado="!listo" @click="pagar">
        <BaseIcono nombre="billetera" class="size-4" />
        Pagar {{ formatearSoles(destino.importe) }} con {{ medio }}
      </BaseBoton>
    </div>
  </section>

  <BaseDialogo
    :abierto="abierto"
    :titulo="`Pagar con ${medio}`"
    :obligatorio="trabajando"
    @cerrar="cerrar"
  >
    <div class="px-5 py-6 sm:px-7" aria-live="polite">
      <template v-if="destino">
        <p class="text-[13px] text-secundario">
          {{ formatearSoles(destino.importe) }} a {{ destino.proveedor }} ·
          {{ destino.concepto }}
        </p>

        <div
          v-if="trabajando && etapa !== 'pagado'"
          role="status"
          class="mt-6 flex flex-col items-center gap-3 py-6 text-center"
        >
          <span
            aria-hidden="true"
            class="size-10 animate-girar rounded-full border-4 border-acento border-t-transparent"
          />
          <p class="text-[15px] font-extrabold">Estamos procesando tu pago</p>
          <p class="text-[12px] text-secundario">
            Esto puede tomar un minuto. No cierres esta ventana.
          </p>
        </div>

        <BaseAviso
          v-if="fallo && yapeo"
          :tono="enDuda ? 'aviso' : 'error'"
          class="mt-5"
          :titulo="
            enDuda
              ? 'No sabemos si el dinero salió'
              : enviado
                ? 'El pago se hizo, pero falta su constancia'
                : 'No se envió dinero'
          "
        >
          {{ yapeo.error_mensaje }}
        </BaseAviso>

        <template v-if="etapa === 'pagado' && pago">
          <div class="mt-5 text-center">
            <span
              aria-hidden="true"
              class="mx-auto mb-3 grid size-14 place-items-center rounded-full bg-exito-fondo text-exito"
            >
              <BaseIcono nombre="check" class="size-7" />
            </span>
            <p class="text-[18px] font-extrabold">
              Pagaste {{ formatearSoles(pago.importe) }} con {{ medio }}
            </p>
            <p class="text-[12px] text-secundario">El pago quedó registrado y confirmado.</p>
          </div>
          <dl
            class="mt-4 grid grid-cols-2 gap-3 border-y border-dashed border-borde py-4 text-[12px]"
          >
            <div>
              <dt class="text-secundario">Para</dt>
              <dd class="font-bold">{{ yapeo?.destinatario ?? destino.proveedor }}</dd>
            </div>
            <div v-if="operacion">
              <dt class="text-secundario">N.º de operación</dt>
              <dd class="font-bold">{{ operacion }}</dd>
            </div>
          </dl>
          <img
            v-if="vista"
            :src="vista"
            :alt="`Constancia de ${medio}`"
            class="mx-auto mt-4 max-h-[420px] rounded-lg border border-borde"
          />
        </template>

        <BaseAviso v-for="aviso in yapeo?.avisos ?? []" :key="aviso" tono="aviso" class="mt-4">
          {{ aviso }}
        </BaseAviso>
        <BaseAviso v-if="error" tono="error" class="mt-5">{{ error }}</BaseAviso>

        <div class="mt-6 flex flex-wrap justify-end gap-2">
          <BaseBoton v-if="yapeo?.captura" variante="secundario" @click="bajarCaptura">
            <BaseIcono nombre="descarga" class="size-4" />
            Descargar la constancia
          </BaseBoton>
          <BaseBoton v-if="porRegistrar" variante="secundario" @click="registrar">
            Registrar el pago
          </BaseBoton>
          <BaseBoton v-if="sinEnviar" variante="secundario" @click="pagar">
            Intentar otra vez
          </BaseBoton>
          <BaseBoton v-if="!trabajando" @click="cerrar">
            {{ etapa === 'pagado' ? 'Listo' : 'Cerrar' }}
          </BaseBoton>
        </div>
      </template>
    </div>
  </BaseDialogo>
</template>
