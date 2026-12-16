<script setup lang="ts">
import { useModoPruebaStore } from '@/features/reglas/stores/modoPrueba'
import { computed, onBeforeUnmount, onMounted, reactive, ref, useId } from 'vue'
import { useRouter } from 'vue-router'

import { useSesionStore } from '@/features/acceso/stores/sesion'
import TarjetaCuenta from '@/features/cuenta/components/TarjetaCuenta.vue'
import BilleteraDigital from '@/features/yape/components/BilleteraDigital.vue'
import { ErrorApi } from '@/shared/api/http'
import BaseAviso from '@/shared/components/BaseAviso.vue'
import BaseBoton from '@/shared/components/BaseBoton.vue'
import BaseCampo from '@/shared/components/BaseCampo.vue'
import BaseDialogo from '@/shared/components/BaseDialogo.vue'
import BaseIcono from '@/shared/components/BaseIcono.vue'

import {
  consultarTarjeta,
  eliminarTarjeta,
  registrarTarjeta,
  revelarTarjeta,
} from '../api/proveedores'
import CuentaBancariaPago from '../components/CuentaBancariaPago.vue'
import SelloCifrado from '../components/SelloCifrado.vue'
import { MARCAS, numeroTarjeta, vence } from '../formato'
import type { TarjetaGuardada } from '../types'

/**
 * Los medios de pago del gerente: su tarjeta, sus billeteras digitales y su cuenta bancaria, lado a
 * lado. El titular de la tarjeta no se escribe: es el gerente, con su nombre de Mis datos. De la
 * tarjeta se muestra la marca, los últimos cuatro dígitos, el titular y el vencimiento;
 * el número completo, solo tras escribir la contraseña y por unos segundos. El código de seguridad
 * nunca se muestra. Al guardarla, el servicio de pagos verifica que esté a nombre del gerente con su
 * clave de internet: mientras, «Estamos verificando…», sin nombrar al banco ni al celular.
 */
const router = useRouter()
const sesion = useSesionStore()

const SEGUNDOS_VISIBLE = 30
const tarjeta = ref<TarjetaGuardada | null>(null)
const cargada = ref(false)
const editando = ref(false)
const fallo = ref<string | null>(null)
const exito = ref<string | null>(null)

const datos = reactive({ numero: '', vence: '', cvv: '', clave: '' })
// En modo prueba no se pide la clave de internet: la tarjeta se guarda sin verificar.
const modoPrueba = useModoPruebaStore()
onMounted(() => void modoPrueba.cargar().catch(() => undefined))
const errores = ref<Record<string, string>>({})
const enviando = ref(false)

const pidiendoClave = ref(false)
const contrasena = ref('')
const errorClave = ref<string | null>(null)
const revelando = ref(false)
const numero = ref<string | null>(null)
const restante = ref(0)
let reloj: ReturnType<typeof setInterval> | undefined

const quitando = ref(false)
const confirmarQuitar = ref(false)
const idClave = useId()

const mostrarFormulario = computed(() => cargada.value && (!tarjeta.value || editando.value))

function salir(error: unknown): boolean {
  if (error instanceof ErrorApi && error.codigo === 'NO_AUTENTICADO') {
    sesion.olvidar()
    void router.replace({ name: 'inicio-sesion' })
    return true
  }
  return false
}

async function cargar() {
  try {
    tarjeta.value = (await consultarTarjeta()).tarjeta
    cargada.value = true
  } catch (error) {
    if (!salir(error)) fallo.value = 'No pudimos cargar tu tarjeta. Revisa tu conexión.'
  }
}

function formatearNumero(valor: string) {
  datos.numero = numeroTarjeta(valor).slice(0, 23)
}

function formatearVence(valor: string) {
  const digitos = valor.replace(/\D/g, '').slice(0, 4)
  datos.vence = digitos.length > 2 ? `${digitos.slice(0, 2)}/${digitos.slice(2)}` : digitos
}

async function guardar() {
  if (enviando.value) return
  enviando.value = true
  errores.value = {}
  fallo.value = null
  const [mes = '', anio = ''] = datos.vence.split('/')
  try {
    const respuesta = await registrarTarjeta({
      numero: datos.numero.replace(/\D/g, ''),
      vence_mes: mes,
      vence_anio: anio,
      cvv: datos.cvv,
      clave: datos.clave,
    })
    tarjeta.value = respuesta.tarjeta
    editando.value = false
    Object.assign(datos, { numero: '', vence: '', cvv: '', clave: '' })
    exito.value = respuesta.tarjeta.verificada
      ? 'Verificamos que la tarjeta está a tu nombre y la guardamos.'
      : 'Tarjeta guardada. El código de seguridad no se volverá a mostrar.'
  } catch (error) {
    if (salir(error)) return
    if (error instanceof ErrorApi && Object.keys(error.campos).length) errores.value = error.campos
    else fallo.value = error instanceof ErrorApi ? error.message : 'No pudimos guardar la tarjeta.'
  } finally {
    // El código de seguridad y la clave no se quedan en la memoria del formulario.
    datos.cvv = ''
    datos.clave = ''
    enviando.value = false
  }
}

function ocultar() {
  numero.value = null
  restante.value = 0
  clearInterval(reloj)
}

async function revelar() {
  revelando.value = true
  errorClave.value = null
  try {
    numero.value = (await revelarTarjeta(contrasena.value)).numero
    pidiendoClave.value = false
    restante.value = SEGUNDOS_VISIBLE
    clearInterval(reloj)
    reloj = setInterval(() => {
      restante.value -= 1
      if (restante.value <= 0) ocultar()
    }, 1000)
  } catch (error) {
    if (salir(error)) return
    errorClave.value = error instanceof ErrorApi ? error.message : 'No pudimos mostrar el número.'
  } finally {
    contrasena.value = ''
    revelando.value = false
  }
}

async function quitar() {
  quitando.value = true
  try {
    await eliminarTarjeta()
    tarjeta.value = null
    confirmarQuitar.value = false
    ocultar()
    exito.value = 'Quitaste la tarjeta. Sus datos se borraron.'
  } catch (error) {
    if (!salir(error)) fallo.value = error instanceof ErrorApi ? error.message : 'No se pudo.'
  } finally {
    quitando.value = false
  }
}

onMounted(cargar)
onBeforeUnmount(ocultar)
</script>

<template>
  <div class="flex flex-col gap-4">
    <SelloCifrado
      texto="Todo lo de esta página viaja cifrado desde tu navegador y se guarda cifrado. El código de seguridad y las claves de tus billeteras nunca se muestran."
    />

    <div class="grid items-start gap-4 xl:grid-cols-2">
      <TarjetaCuenta
        titulo="Tarjeta"
        descripcion="Con ella pagas a tus proveedores desde Deconsta."
        :cargando="!cargada && !fallo"
        compacta
      >
        <div class="flex flex-col gap-3">
          <BaseAviso v-if="fallo" tono="error">{{ fallo }}</BaseAviso>
          <BaseAviso v-if="exito" tono="exito">{{ exito }}</BaseAviso>

          <div v-if="tarjeta && !editando" class="flex flex-col gap-4 sm:flex-row sm:items-center">
            <div
              class="relative flex aspect-[1.586] w-full max-w-[300px] shrink-0 flex-col justify-between overflow-hidden rounded-[16px] bg-ciruela p-4 text-white shadow-[0_14px_32px_#6b304f40]"
            >
              <span
                aria-hidden="true"
                class="absolute -top-16 -right-12 size-44 rounded-full bg-white/10"
              />
              <div class="relative flex items-center justify-between">
                <span class="text-[12px] font-extrabold tracking-wide">Deconsta</span>
                <span class="text-[12px] font-extrabold">{{ MARCAS[tarjeta.marca] }}</span>
              </div>
              <p
                class="relative text-[16px] font-extrabold tracking-[0.08em] whitespace-nowrap tabular-nums sm:text-[17px]"
                :aria-label="
                  numero ? `Número ${numero}` : `Tarjeta terminada en ${tarjeta.ultimos}`
                "
              >
                {{ numero ? numeroTarjeta(numero) : `•••• •••• •••• ${tarjeta.ultimos}` }}
              </p>
              <div class="relative flex items-end justify-between text-[11px]">
                <span>
                  <span class="block text-[10px] text-white/70">Titular</span>
                  <strong class="font-bold uppercase">{{ tarjeta.titular }}</strong>
                </span>
                <span class="text-right">
                  <span class="block text-[10px] text-white/70">Vence</span>
                  <strong class="font-bold tabular-nums">{{ vence(tarjeta) }}</strong>
                </span>
              </div>
            </div>

            <div class="flex flex-row flex-wrap gap-1 sm:flex-col sm:items-start">
              <p
                v-if="tarjeta.verificada"
                class="flex items-center gap-1 text-[12px] font-bold text-exito"
              >
                <BaseIcono nombre="candado" class="size-4" />
                Verificada a tu nombre
              </p>
              <p v-if="numero" class="text-[12px] font-bold text-aviso" role="status">
                Se ocultará en {{ restante }} s.
              </p>
              <BaseBoton
                v-if="!numero"
                variante="discreto"
                @click="((pidiendoClave = true), (errorClave = null))"
              >
                <BaseIcono nombre="ojo" class="size-4" />
                Ver número
              </BaseBoton>
              <BaseBoton v-else variante="discreto" @click="ocultar">
                <BaseIcono nombre="candado" class="size-4" />
                Ocultar
              </BaseBoton>
              <BaseBoton variante="discreto" @click="((editando = true), (exito = null))">
                <BaseIcono nombre="lapiz" class="size-4" />
                Reemplazar
              </BaseBoton>
              <BaseBoton variante="discreto" @click="confirmarQuitar = true">
                <BaseIcono nombre="cerrar" class="size-4" />
                Quitar
              </BaseBoton>
            </div>
          </div>

          <form
            v-if="mostrarFormulario"
            novalidate
            class="grid gap-x-3 sm:grid-cols-2"
            autocomplete="off"
            @submit.prevent="guardar"
          >
            <BaseCampo
              :model-value="datos.numero"
              etiqueta="Número de la tarjeta"
              modo-entrada="numeric"
              autocompletar="off"
              :maximo="23"
              :error="errores.numero"
              class="sm:col-span-2"
              @update:model-value="formatearNumero"
            />
            <BaseCampo
              :model-value="datos.vence"
              etiqueta="Vence (MM/AA)"
              modo-entrada="numeric"
              autocompletar="off"
              :maximo="5"
              :error="errores.vence"
              @update:model-value="formatearVence"
            />
            <BaseCampo
              v-model="datos.cvv"
              etiqueta="Código de seguridad"
              tipo="password"
              modo-entrada="numeric"
              autocompletar="off"
              :maximo="4"
              :error="errores.cvv"
            />
            <BaseCampo
              v-if="!modoPrueba.activo"
              v-model="datos.clave"
              etiqueta="Clave de internet"
              tipo="password"
              modo-entrada="numeric"
              autocompletar="off"
              :maximo="6"
              :error="errores.clave"
              :ayuda="
                tarjeta?.con_clave
                  ? 'La de tu banca por internet. Déjala vacía para usar la que ya guardaste.'
                  : 'La de tu banca por internet: con ella verificamos que la tarjeta es tuya.'
              "
              class="sm:col-span-2"
            />
            <p
              v-if="enviando"
              role="status"
              class="flex items-center gap-2 rounded-[7px] bg-acento-suave px-3 py-2 text-[12px] font-bold text-acento sm:col-span-2"
            >
              <span
                aria-hidden="true"
                class="size-3.5 shrink-0 animate-girar rounded-full border-2 border-current border-t-transparent"
              />
              {{
                modoPrueba.activo
                  ? 'Estamos guardando tu tarjeta.'
                  : 'Estamos verificando que la tarjeta esté a tu nombre.'
              }}
            </p>
            <p
              v-if="modoPrueba.activo"
              class="rounded-[7px] bg-aviso-fondo px-3 py-2 text-[12px] text-aviso sm:col-span-2"
            >
              Modo prueba: no se pide tu clave de internet ni se verifica la tarjeta. El servicio de
              pagos usa la clave que tiene configurada.
            </p>
            <div class="flex flex-col-reverse gap-2 sm:col-span-2 sm:flex-row sm:justify-end">
              <BaseBoton
                v-if="tarjeta"
                variante="discreto"
                :deshabilitado="enviando"
                @click="editando = false"
              >
                Cancelar
              </BaseBoton>
              <BaseBoton tipo="submit" :cargando="enviando">
                <BaseIcono nombre="candado" class="size-4" />
                Guardar tarjeta
              </BaseBoton>
            </div>
          </form>
        </div>
      </TarjetaCuenta>

      <div class="flex flex-col gap-4">
        <BilleteraDigital />
        <CuentaBancariaPago />
      </div>
    </div>

    <BaseDialogo
      :abierto="pidiendoClave"
      titulo="Confirma que eres tú"
      @cerrar="((pidiendoClave = false), (contrasena = ''))"
    >
      <template #icono><BaseIcono nombre="candado" class="size-5" /></template>
      <p class="mt-3 text-[13px] text-secundario">
        Escribe tu contraseña para ver el número completo por {{ SEGUNDOS_VISIBLE }} segundos.
      </p>
      <form class="mt-4" novalidate @submit.prevent="revelar">
        <label :for="idClave" class="text-[12px] font-bold">Contraseña</label>
        <input
          :id="idClave"
          v-model="contrasena"
          type="password"
          autocomplete="current-password"
          :aria-invalid="errorClave ? 'true' : undefined"
          class="mt-1.5 min-h-11 w-full rounded-[7px] border bg-white px-3 text-[14px]"
          :class="errorClave ? 'border-error' : 'border-control hover:border-tinta'"
        />
        <p v-if="errorClave" class="mt-1 text-[12px] text-error">{{ errorClave }}</p>
        <div class="mt-5 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <BaseBoton variante="discreto" @click="pidiendoClave = false">Cancelar</BaseBoton>
          <BaseBoton tipo="submit" :cargando="revelando">Ver el número</BaseBoton>
        </div>
      </form>
    </BaseDialogo>

    <BaseDialogo
      :abierto="confirmarQuitar"
      titulo="¿Quitar la tarjeta?"
      @cerrar="confirmarQuitar = false"
    >
      <template #icono><BaseIcono nombre="alerta" class="size-5" /></template>
      <p class="mt-3 text-[13px] text-secundario">
        Se borran su número, su vencimiento y su código de seguridad. Para pagar a tus proveedores
        tendrás que registrar otra.
      </p>
      <div class="mt-5 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
        <BaseBoton variante="discreto" @click="confirmarQuitar = false">Cancelar</BaseBoton>
        <BaseBoton :cargando="quitando" @click="quitar">Quitar la tarjeta</BaseBoton>
      </div>
    </BaseDialogo>
  </div>
</template>
