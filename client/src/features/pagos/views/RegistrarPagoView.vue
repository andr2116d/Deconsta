<script setup lang="ts">
import { computed, nextTick, onMounted, ref, useId } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import { useSesionStore } from '@/features/acceso/stores/sesion'
import { cuandoVence } from '@/features/calendario/fechas'
import { ACEPTAR } from '@/features/deudas/composables/useAnalisisDocumento'
import { formatearFecha, nombresLugares, textoVencida } from '@/features/deudas/catalogo'
import { formatearSoles } from '@/features/reglas/importes'
import { useModoPruebaStore } from '@/features/reglas/stores/modoPrueba'
import { tasa } from '@/features/deudas/mora'
import PagarConYape from '@/features/yape/components/PagarConYape.vue'
import { ErrorApi } from '@/shared/api/http'
import BaseAviso from '@/shared/components/BaseAviso.vue'
import BaseBoton from '@/shared/components/BaseBoton.vue'
import BaseDialogo from '@/shared/components/BaseDialogo.vue'
import BaseIcono from '@/shared/components/BaseIcono.vue'

import { listarPorPagar, registrarPago } from '../api/pagos'
import ComprobanteCargado from '../components/ComprobanteCargado.vue'
import ConfirmacionPago from '../components/ConfirmacionPago.vue'
import DeclararMora from '../components/DeclararMora.vue'
import {
  aCentimos,
  MAXIMO_VOUCHERS,
  useComprobantes,
  type Voucher,
} from '../composables/useComprobantes'
import type { CuotaPorPagar, Mora, Pago } from '../types'

/**
 * Registrar el pago de una cuota: se suben los vouchers (varios si un agente la cobró por partes),
 * cada uno se revisa contra la cuota y, cuando los listos suman la cuota, se registra. El backend
 * vuelve a comprobarlo todo; aquí solo se orienta.
 */
const route = useRoute()
const router = useRouter()
const sesion = useSesionStore()
const rol = computed(() => sesion.usuario?.rol ?? 'asistente')

const carga = ref<'cargando' | 'listo' | 'no_disponible' | 'error'>('cargando')
const cuota = ref<CuotaPorPagar | null>(null)
const hoy = ref('')
const pausado = ref(false)
const pago = ref<Pago | null>(null)
const enviando = ref(false)
const fallo = ref<ErrorApi | null>(null)
const entrada = ref<HTMLInputElement>()
const encima = ref(false)
const idAyuda = useId()

const {
  vouchers,
  listos,
  trabajando,
  sumaCentimos,
  bloqueado: bloqueadoAhora,
  agregar,
  quitar,
  completar,
} = useComprobantes(
  () => cuota.value?.deuda_id ?? '',
  () => cuota.value?.cuota ?? 1,
)

const bloqueado = computed(() => pausado.value || bloqueadoAhora.value)
// Declarando la mora: con el voucher que ya la pagó, si viene de uno.
const declarando = ref<{ archivo: File | null; mora: string | null } | null>(null)
const avisoMora = ref<string | null>(null)
const moraEspera = computed(() => cuota.value?.mora?.estado === 'por_aprobar')
const moraAprobada = computed(() =>
  cuota.value?.mora?.estado === 'aprobada' ? aCentimos(cuota.value.mora.importe) : 0,
)
const cuotaCentimos = computed(() => aCentimos(cuota.value?.importe))
// Con la mora aprobada vale la cuota con ella o, si la empresa no la cobró, solo la cuota.
const objetivoCentimos = computed(() =>
  moraAprobada.value && sumaCentimos.value > cuotaCentimos.value
    ? cuotaCentimos.value + moraAprobada.value
    : cuotaCentimos.value,
)
// Con mora diaria vale la cuota con hasta la mora del día del voucher: lo que falte de mora queda
// pendiente. El backend calcula la mora de ese día; aquí basta con que cubra la cuota.
const moraDiaria = computed(() => Boolean(cuota.value?.mora_diaria))
const faltaCentimos = computed(() =>
  moraDiaria.value
    ? Math.max(0, cuotaCentimos.value - sumaCentimos.value)
    : objetivoCentimos.value - sumaCentimos.value,
)
const soles = (centimos: number) => formatearSoles(centimos / 100)
const porPartes = computed(
  () =>
    faltaCentimos.value > 0 &&
    listos.value.some((v) => v.comprobante?.senales.some((s) => s.codigo === 'PAGO_PARCIAL')),
)
// En modo prueba del voucher solo se revisa el monto: los vouchers se suman sin importar dónde ni
// cuándo se pagaron, y el mismo puede subirse más de una vez.
const modoPrueba = useModoPruebaStore()
onMounted(() => void modoPrueba.cargar(true).catch(() => undefined))
// Con mora diaria, lo que se debe hoy: la cuota con su mora del día.
const moraHoyCentimos = computed(() => (moraDiaria.value ? aCentimos(cuota.value?.mora_hoy) : 0))
const totalHoyCentimos = computed(() => cuotaCentimos.value + moraHoyCentimos.value)
const cubiertoCentimos = computed(() => sumaCentimos.value)
// Lo que falta se cuenta contra lo que se debe hoy: la cuota con su mora del día.
const faltaMostrada = computed(() =>
  moraHoyCentimos.value ? totalHoyCentimos.value - cubiertoCentimos.value : faltaCentimos.value,
)
// Cubre la cuota, pero no toda la mora de hoy: se registra y lo demás queda pendiente.
const moraQuedaPendiente = computed(
  () => listos.value.length > 0 && faltaCentimos.value === 0 && faltaMostrada.value > 0,
)
const objetivoMostrado = computed(() => totalHoyCentimos.value || cuotaCentimos.value)
const puedeRegistrar = computed(
  () =>
    listos.value.length > 0 &&
    !trabajando.value &&
    faltaCentimos.value === 0 &&
    faltaMostrada.value >= 0 &&
    !bloqueado.value &&
    !moraEspera.value,
)
const sinSubir = computed(() => bloqueado.value || moraEspera.value || declarando.value !== null)
const lleno = computed(() => vouchers.length >= MAXIMO_VOUCHERS)

function sesionTerminada() {
  sesion.olvidar()
  router.replace({ name: 'inicio-sesion' })
}

async function cargar() {
  carga.value = 'cargando'
  const deudaId = String(route.query.deuda ?? '')
  // Sin cuota (desde un aviso), la próxima que falta pagar de esa deuda.
  const numero = route.query.cuota ? Number(route.query.cuota) : null
  try {
    const porPagar = await listarPorPagar()
    hoy.value = porPagar.hoy
    pausado.value = porPagar.registro_bloqueado
    cuota.value =
      porPagar.cuotas.find(
        (c) => c.deuda_id === deudaId && (numero === null || c.cuota === numero),
      ) ?? null
    carga.value = cuota.value ? 'listo' : 'no_disponible'
  } catch (error) {
    if (error instanceof ErrorApi && error.codigo === 'NO_AUTENTICADO') return sesionTerminada()
    carga.value = 'error'
  }
}

function declararDesde(voucher: Voucher) {
  const pagado = aCentimos(voucher.comprobante?.lectura?.importe)
  const exceso = pagado - cuotaCentimos.value
  declarando.value = {
    archivo: voucher.archivo,
    mora: exceso > 0 ? (exceso / 100).toFixed(2) : null,
  }
}

async function alDeclarar(mora: Mora) {
  declarando.value = null
  avisoMora.value =
    mora.estado === 'aprobada'
      ? 'Registraste la mora. Ya puedes pagar la cuota con ella.'
      : 'Le enviamos la mora a tu gerente. Te avisaremos cuando la apruebe o la rechace.'
  await cargar()
}

function tomar(lista: FileList | null | undefined) {
  for (const archivo of Array.from(lista ?? [])) {
    if (vouchers.length >= MAXIMO_VOUCHERS) break
    void agregar(archivo)
  }
}

function alElegir(evento: Event) {
  const elemento = evento.target as HTMLInputElement
  tomar(elemento.files)
  elemento.value = ''
}

function alSoltar(evento: DragEvent) {
  encima.value = false
  if (!sinSubir.value) tomar(evento.dataTransfer?.files)
}

// El gerente puede registrar el pago aunque el sistema no acepte sus vouchers; el backend lo
// permite solo a él y nunca con un voucher repetido o que aún se revisa.
const OMITIBLES = new Set(['listo', 'rechazado', 'ilegible', 'fallido'])
const omitibles = computed(() =>
  vouchers.filter((v) => v.etapa === 'terminado' && OMITIBLES.has(v.comprobante?.estado ?? '')),
)
const puedeOmitir = computed(
  () =>
    rol.value === 'gerente' &&
    !puedeRegistrar.value &&
    !trabajando.value &&
    !moraEspera.value &&
    omitibles.value.length > 0,
)
const confirmandoOmision = ref(false)

async function registrar(omitir = false) {
  if (!cuota.value || enviando.value || !(omitir ? puedeOmitir.value : puedeRegistrar.value)) {
    return
  }
  enviando.value = true
  fallo.value = null
  try {
    pago.value = await registrarPago({
      deuda_id: cuota.value.deuda_id,
      cuota: cuota.value.cuota,
      comprobantes: (omitir ? omitibles.value : listos.value).map((v) => v.comprobante!.id),
      ...(omitir ? { omitir_verificacion: true } : {}),
    })
    confirmandoOmision.value = false
    await nextTick()
    document.getElementById('titulo-seccion')?.focus()
  } catch (error) {
    if (error instanceof ErrorApi && error.codigo === 'NO_AUTENTICADO') return sesionTerminada()
    fallo.value =
      error instanceof ErrorApi
        ? error
        : new ErrorApi(0, { code: 'ERROR_INTERNO', detail: 'Ocurrió un error inesperado.' })
    if (fallo.value.codigo === 'REGISTRO_PAGOS_BLOQUEADO') pausado.value = true
  } finally {
    enviando.value = false
  }
}

onMounted(cargar)
</script>

<template>
  <ConfirmacionPago v-if="pago" :pago="pago" />

  <section v-else aria-labelledby="titulo-seccion">
    <RouterLink
      :to="{ name: 'pagos-por-completar' }"
      class="mb-4 inline-flex min-h-8 items-center gap-1 text-[12px] font-bold text-acento hover:underline"
    >
      <BaseIcono nombre="derecha" class="size-3.5 rotate-180" />
      {{ rol === 'asistente' ? 'Pagos por completar' : 'Por pagar' }}
    </RouterLink>
    <h1
      id="titulo-seccion"
      tabindex="-1"
      class="text-[26px] leading-tight font-extrabold tracking-[-0.03em] focus:outline-none sm:text-[32px]"
    >
      Deja constancia del pago.
    </h1>
    <p class="mt-2 mb-6 max-w-[62ch] text-[13px] text-secundario">
      Sube el voucher o la captura de la operación. Revisamos que corresponda a esta cuota antes de
      registrarlo.
    </p>

    <div
      v-if="carga === 'cargando'"
      aria-hidden="true"
      class="h-[260px] rounded-[14px] border border-borde bg-white motion-safe:animate-pulse"
    />

    <div v-else-if="carga === 'error'" class="flex flex-col items-start gap-3">
      <BaseAviso tono="error" titulo="No pudimos cargar la cuota" class="w-full">
        Revisa tu conexión y vuelve a intentarlo.
      </BaseAviso>
      <BaseBoton variante="secundario" @click="cargar">Volver a intentar</BaseBoton>
    </div>

    <BaseAviso
      v-else-if="carga === 'no_disponible' || !cuota"
      tono="info"
      titulo="Esta cuota ya no está por pagar"
    >
      Puede que ya tenga un pago registrado, que espere la autorización del gerente o que la deuda
      se haya anulado.
    </BaseAviso>

    <div v-else class="grid gap-6 lg:grid-cols-[minmax(0,1fr)_320px] lg:gap-8">
      <div class="flex min-w-0 flex-col gap-4">
        <article class="rounded-[14px] border border-borde bg-white p-5">
          <div class="flex flex-wrap items-start justify-between gap-3">
            <div class="min-w-0">
              <h2 class="text-[18px] font-extrabold">{{ cuota.concepto }}</h2>
              <p class="mt-0.5 text-[12px] text-secundario">
                <template v-if="cuota.cuotas > 1">
                  Cuota {{ cuota.cuota }} de {{ cuota.cuotas }} ·
                </template>
                <template v-if="cuota.codigo_pago">Código {{ cuota.codigo_pago }}</template>
                <template v-if="cuota.codigo_pago && cuota.lugares_pago.length"> · </template>
                <template v-if="cuota.lugares_pago.length">
                  Se paga en: {{ nombresLugares(cuota.lugares_pago) }}
                </template>
              </p>
            </div>
            <div class="text-right">
              <strong class="block text-[26px] font-extrabold tracking-[-0.03em]">
                {{ formatearSoles(cuota.importe) }}
              </strong>
              <small
                v-if="moraDiaria && Number(cuota.mora_hoy) > 0"
                class="text-[12px] font-bold text-error"
              >
                + {{ formatearSoles(cuota.mora_hoy!) }} de mora hoy
              </small>
            </div>
          </div>
          <p
            class="mt-3 inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[11px] font-bold"
            :class="cuota.vencida_hace ? 'bg-error-fondo text-error' : 'bg-fondo text-secundario'"
          >
            <BaseIcono :nombre="cuota.vencida_hace ? 'alerta' : 'calendario'" class="size-3.5" />
            {{
              cuota.vencida_hace
                ? textoVencida(cuota.vencida_hace)
                : cuandoVence(cuota.vence_el, hoy)
            }}
            · {{ formatearFecha(cuota.vence_el) }}
          </p>
        </article>

        <BaseAviso
          v-if="moraDiaria"
          :tono="Number(cuota.mora_hoy) > 0 ? 'aviso' : 'info'"
          :titulo="`Cobra ${tasa(cuota.mora_diaria!)} diario de mora`"
        >
          <template v-if="Number(cuota.mora_hoy) > 0">
            Hoy se deben
            {{ soles(cuotaCentimos + aCentimos(cuota.mora_hoy)) }}:
            {{ formatearSoles(cuota.importe) }} de la cuota y
            {{ formatearSoles(cuota.mora_hoy!) }} por {{ cuota.mora_dias }}
            {{ cuota.mora_dias === 1 ? 'día' : 'días' }} de atraso.
          </template>
          <template v-else>Aún no vence: si se paga a tiempo, no hay mora.</template>
          Vale lo que se debía el día del voucher. Si se pagó sin la mora, el pago se registra y la
          mora queda pendiente para completarla con otro voucher.
        </BaseAviso>

        <PagarConYape
          v-if="rol === 'asistente' && !bloqueado && !moraEspera && !vouchers.length"
          :deuda-id="cuota.deuda_id"
          :cuota="cuota.cuota"
          @pagado="(registrado) => (pago = registrado)"
        />

        <BaseAviso
          v-if="cuota.devuelto_por && !bloqueado"
          tono="aviso"
          titulo="Tu gerente devolvió el pago anterior"
        >
          {{ cuota.devuelto_por }} Sube el comprobante correcto: el anterior ya no se puede usar.
        </BaseAviso>
        <BaseAviso v-if="bloqueado" tono="error" titulo="Tu registro de pagos está en pausa">
          Varios comprobantes no correspondían a sus cuotas. Tu gerente ya recibió un aviso y puede
          permitirte registrar pagos otra vez.
        </BaseAviso>
        <BaseAviso v-if="avisoMora" tono="exito">{{ avisoMora }}</BaseAviso>
        <template v-if="!bloqueado">
          <BaseAviso v-if="moraEspera" tono="info" titulo="La mora espera a tu gerente">
            Declaraste una mora de {{ formatearSoles(cuota.mora!.importe) }}. Cuando tu gerente la
            apruebe o la rechace, podrás registrar el pago.
          </BaseAviso>
          <BaseAviso v-else-if="moraAprobada" tono="exito" titulo="Mora aprobada">
            Paga {{ soles(cuotaCentimos + moraAprobada) }}, con la mora de
            {{ formatearSoles(cuota.mora!.importe) }}, o solo la cuota si al final la empresa no la
            cobró.
          </BaseAviso>
          <template v-else-if="cuota.vencida_hace && !moraDiaria">
            <BaseAviso
              v-if="cuota.mora?.estado === 'rechazada'"
              tono="aviso"
              titulo="Tu gerente rechazó la mora"
            >
              {{ cuota.mora.motivo_decision }} La cuota se paga sin la mora.
            </BaseAviso>
            <DeclararMora
              v-if="declarando"
              :cuota="cuota"
              :archivo-inicial="declarando.archivo"
              :mora-inicial="declarando.mora"
              @declarada="alDeclarar"
              @cancelar="declarando = null"
              @sesion-terminada="sesionTerminada"
            />
            <div
              v-else
              class="flex flex-col gap-3 rounded-[14px] bg-aviso-fondo p-4 text-[13px] text-aviso sm:flex-row sm:items-center"
            >
              <p class="flex-1">
                <strong class="block">Ya venció: ¿la empresa te cobra mora?</strong>
                Decláralo con una prueba antes o después de pagar. Si pagaste solo la cuota, sube el
                voucher con normalidad.
              </p>
              <BaseBoton
                variante="secundario"
                class="shrink-0"
                @click="declarando = { archivo: null, mora: null }"
              >
                Declarar la mora
              </BaseBoton>
            </div>
          </template>
        </template>

        <div
          class="flex flex-col items-center rounded-[14px] border border-dashed p-6 text-center transition-colors duration-200"
          :class="[
            encima ? 'border-acento bg-acento-suave' : 'border-[#ad96a6] bg-[#f5f0f4]',
            sinSubir || lleno ? 'opacity-60' : '',
          ]"
          @dragenter.prevent="encima = !sinSubir"
          @dragover.prevent="encima = !sinSubir"
          @dragleave.prevent="encima = false"
          @drop.prevent="alSoltar"
        >
          <input
            ref="entrada"
            type="file"
            multiple
            class="sr-only"
            tabindex="-1"
            aria-hidden="true"
            :accept="ACEPTAR"
            @change="alElegir"
          />
          <span
            aria-hidden="true"
            class="mb-3 grid size-12 place-items-center rounded-[14px] bg-white text-acento"
          >
            <BaseIcono nombre="archivo" class="size-6" />
          </span>
          <h2 class="text-[15px] font-extrabold">
            {{ vouchers.length ? 'Sube otro voucher' : 'Suelta aquí el voucher' }}
          </h2>
          <p :id="idAyuda" class="mt-1.5 mb-4 max-w-[360px] text-[12px] text-secundario">
            Foto o captura de hasta 10 MB donde se vean el importe, la fecha y el número de
            operación. Si el agente te cobró por partes, sube todos sus vouchers.
          </p>
          <BaseBoton
            :aria-describedby="idAyuda"
            :deshabilitado="sinSubir || lleno"
            @click="entrada?.click()"
          >
            Elegir {{ vouchers.length ? 'otro voucher' : 'voucher' }}
          </BaseBoton>
        </div>

        <TransitionGroup
          v-if="vouchers.length"
          tag="div"
          class="flex flex-col gap-3"
          leave-active-class="transition duration-200 ease-in"
          leave-to-class="opacity-0 -translate-x-2"
        >
          <ComprobanteCargado
            v-for="(voucher, indice) in vouchers"
            :key="voucher.clave"
            :voucher="voucher"
            :numero="indice + 1"
            :bloqueado="enviando"
            :importe="cuota.importe"
            :hoy="hoy"
            @quitar="quitar(voucher.clave)"
            @completado="(c) => completar(voucher.clave, c)"
            @declarar-mora="declararDesde(voucher)"
          />
        </TransitionGroup>
      </div>

      <aside class="flex flex-col gap-4 self-start lg:sticky lg:top-[156px]">
        <div class="rounded-[14px] border border-borde bg-white p-5">
          <h2 class="text-[15px] font-extrabold">Resumen del pago</h2>
          <dl class="mt-3 flex flex-col gap-2 text-[13px]">
            <div class="flex justify-between">
              <dt class="text-secundario">Cuota</dt>
              <dd class="font-bold">{{ formatearSoles(cuota.importe) }}</dd>
            </div>
            <div v-if="moraAprobada" class="flex justify-between">
              <dt class="text-secundario">Mora aprobada</dt>
              <dd class="font-bold">+ {{ soles(moraAprobada) }}</dd>
            </div>
            <div v-else-if="moraHoyCentimos" class="flex justify-between text-error">
              <dt>
                Mora de hoy ({{ cuota.mora_dias }} {{ cuota.mora_dias === 1 ? 'día' : 'días' }})
              </dt>
              <dd class="font-bold">+ {{ soles(moraHoyCentimos) }}</dd>
            </div>
            <div class="flex justify-between">
              <dt class="text-secundario">
                {{ listos.length === 1 ? '1 voucher listo' : `${listos.length} vouchers listos` }}
              </dt>
              <dd class="font-bold">{{ soles(cubiertoCentimos) }}</dd>
            </div>
            <div
              class="flex justify-between border-t border-dashed border-borde pt-2"
              :class="faltaMostrada === 0 && listos.length ? 'text-exito' : ''"
            >
              <dt>{{ faltaMostrada < 0 ? 'Sobra' : 'Falta' }}</dt>
              <dd class="font-extrabold" aria-live="polite">
                {{ soles(Math.abs(faltaMostrada)) }}
              </dd>
            </div>
          </dl>
          <div
            class="mt-3 h-1.5 overflow-hidden rounded-full bg-fondo"
            role="progressbar"
            aria-label="Cuánto de la cuota cubren los vouchers listos"
            :aria-valuenow="
              Math.min(100, Math.round((cubiertoCentimos / (objetivoMostrado || 1)) * 100))
            "
            aria-valuemin="0"
            aria-valuemax="100"
          >
            <span
              class="block h-full rounded-full transition-[width] duration-500 motion-reduce:transition-none"
              :class="faltaMostrada < 0 ? 'bg-error' : 'bg-acento'"
              :style="{
                width: `${Math.min(100, (cubiertoCentimos / (objetivoMostrado || 1)) * 100)}%`,
              }"
            />
          </div>

          <p v-if="porPartes" class="mt-3 rounded-lg bg-rosa p-3 text-[12px] text-ciruela">
            <template v-if="modoPrueba.activo">
              <strong class="block">¿Se pagó por partes?</strong>
              Sube los otros vouchers: juntos deben sumar la cuota. Falta
              {{ soles(faltaCentimos) }}.
            </template>
            <template v-else>
              <strong class="block">¿El agente te lo cobró por partes?</strong>
              Sube los otros vouchers del mismo día: juntos deben sumar la cuota. Falta
              {{ soles(faltaCentimos) }}.
            </template>
          </p>
          <p v-else-if="faltaMostrada < 0" class="mt-3 text-[12px] text-error">
            Los vouchers listos suman más de lo que se debe hoy: quita el que no corresponde.
          </p>
          <p
            v-else-if="moraQuedaPendiente"
            class="mt-3 rounded-lg bg-aviso-fondo p-3 text-[12px] text-tinta"
          >
            <strong class="block">Falta la mora de hoy</strong>
            Cubre la cuota, pero faltan {{ soles(faltaMostrada) }} de mora. Puedes registrar el
            pago: esa mora queda pendiente para completarla con otro voucher.
          </p>

          <BaseAviso v-if="fallo" tono="error" class="mt-3 text-left">
            {{ fallo.message }}
          </BaseAviso>
          <BaseBoton
            class="mt-4"
            ancho="completo"
            :cargando="enviando"
            :deshabilitado="!puedeRegistrar"
            @click="registrar()"
          >
            Registrar pago
            <BaseIcono nombre="derecha" class="size-4" />
          </BaseBoton>
          <BaseBoton
            v-if="puedeOmitir"
            class="mt-2"
            variante="secundario"
            ancho="completo"
            :deshabilitado="enviando"
            @click="confirmandoOmision = true"
          >
            Registrar sin la verificación
          </BaseBoton>
          <p class="mt-2.5 text-[11px] text-secundario">
            {{
              rol === 'gerente'
                ? 'Quedará confirmado a tu nombre.'
                : 'Quedará registrado como pagado.'
            }}
          </p>
        </div>
      </aside>
    </div>

    <BaseDialogo
      :abierto="confirmandoOmision"
      titulo="¿Registrar el pago sin la verificación?"
      @cerrar="confirmandoOmision = false"
    >
      <template #icono>
        <BaseIcono nombre="alerta" class="size-5" />
      </template>
      <p class="mt-3 text-[13px] text-secundario">
        El sistema no aceptó el voucher. Si lo registras igual, el pago de
        <strong class="text-tinta">{{ formatearSoles(cuota?.importe ?? 0) }}</strong> quedará
        confirmado a tu nombre, con la verificación omitida y confianza 0 %.
      </p>
      <BaseAviso v-if="fallo" tono="error" class="mt-3">{{ fallo.message }}</BaseAviso>
      <div class="mt-5 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
        <BaseBoton variante="discreto" @click="confirmandoOmision = false">Volver</BaseBoton>
        <BaseBoton :cargando="enviando" @click="registrar(true)">Registrar igual</BaseBoton>
      </div>
    </BaseDialogo>
  </section>
</template>
