<script setup lang="ts">
import { tasa } from '@/features/deudas/mora'
import { computed, onMounted, ref } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import { useSesionStore } from '@/features/acceso/stores/sesion'
import { formatearFecha } from '@/features/deudas/catalogo'
import { ErrorApi } from '@/shared/api/http'
import BaseAviso from '@/shared/components/BaseAviso.vue'
import BaseBoton from '@/shared/components/BaseBoton.vue'
import BaseIcono from '@/shared/components/BaseIcono.vue'

import { archivarProveedor, consultarProveedor } from '../api/proveedores'
import SelloCifrado from '../components/SelloCifrado.vue'
import { BILLETERAS, MONEDAS, TIPOS_CUENTA, celular } from '../formato'
import type { Proveedor } from '../types'

/** La ficha de un proveedor, descifrada solo en este navegador. */
const route = useRoute()
const router = useRouter()
const sesion = useSesionStore()

const id = computed(() => String(route.params.id ?? ''))
const proveedor = ref<Proveedor | null>(null)
const fallo = ref<string | null>(null)
const cambiando = ref(false)
const copiado = ref<string | null>(null)

function salir(error: unknown): boolean {
  if (error instanceof ErrorApi && error.codigo === 'NO_AUTENTICADO') {
    sesion.olvidar()
    void router.replace({ name: 'inicio-sesion' })
    return true
  }
  return false
}

async function cargar() {
  fallo.value = null
  try {
    proveedor.value = await consultarProveedor(id.value)
  } catch (error) {
    if (salir(error)) return
    fallo.value =
      error instanceof ErrorApi && error.codigo === 'PROVEEDOR_NO_ENCONTRADO'
        ? 'Ese proveedor no existe en tu espacio.'
        : 'No pudimos cargar el proveedor. Revisa tu conexión.'
  }
}

async function alternarArchivo() {
  if (!proveedor.value) return
  cambiando.value = true
  try {
    await archivarProveedor(proveedor.value.id, !proveedor.value.archivado)
    await cargar()
  } catch (error) {
    if (!salir(error)) fallo.value = error instanceof ErrorApi ? error.message : 'No se pudo.'
  } finally {
    cambiando.value = false
  }
}

async function copiar(clave: string, valor: string) {
  try {
    await navigator.clipboard.writeText(valor)
    copiado.value = clave
    setTimeout(() => copiado.value === clave && (copiado.value = null), 2000)
  } catch {
    copiado.value = null
  }
}

onMounted(cargar)
</script>

<template>
  <section aria-labelledby="titulo-seccion">
    <nav aria-label="Ruta" class="mb-4 text-[12px] font-bold text-secundario">
      <ol class="flex items-center gap-1.5">
        <li>
          <RouterLink :to="{ name: 'proveedores' }" class="hover:text-acento hover:underline">
            Proveedores
          </RouterLink>
        </li>
        <li aria-hidden="true"><BaseIcono nombre="derecha" class="size-3.5" /></li>
        <li aria-current="page" class="text-tinta">{{ proveedor?.nombre ?? 'Proveedor' }}</li>
      </ol>
    </nav>

    <BaseAviso v-if="fallo" tono="error" class="mb-5">{{ fallo }}</BaseAviso>

    <div
      v-if="!proveedor && !fallo"
      aria-hidden="true"
      class="h-[320px] rounded-[16px] border border-borde bg-white motion-safe:animate-pulse"
    />

    <template v-if="proveedor">
      <header class="mb-6 flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
        <div class="flex items-center gap-4">
          <RouterLink
            :to="{ name: 'proveedores' }"
            aria-label="Volver a proveedores"
            class="grid size-12 shrink-0 place-items-center rounded-full bg-white text-acento ring-1 ring-borde transition-colors hover:bg-acento-suave"
          >
            <BaseIcono nombre="izquierda" class="size-5" />
          </RouterLink>
          <div>
            <h1
              id="titulo-seccion"
              tabindex="-1"
              class="text-[26px] leading-tight font-extrabold tracking-[-0.03em] focus:outline-none sm:text-[32px]"
            >
              {{ proveedor.nombre }}
              <span
                v-if="proveedor.archivado"
                class="ml-2 align-middle rounded-full bg-fondo px-2.5 py-1 text-[11px] font-bold text-secundario"
              >
                Archivado
              </span>
            </h1>
            <p class="text-[13px] text-secundario tabular-nums">
              {{ proveedor.razon_social }}, RUC {{ proveedor.ruc }}
            </p>
          </div>
        </div>
        <div class="flex flex-wrap gap-2">
          <RouterLink
            :to="{ name: 'editar-proveedor', params: { id: proveedor.id } }"
            class="inline-flex min-h-11 items-center gap-2 rounded-[9px] border border-borde bg-white px-4 text-[13px] font-bold transition-colors hover:border-control hover:bg-fondo"
          >
            <BaseIcono nombre="lapiz" class="size-4" />
            Editar
          </RouterLink>
          <BaseBoton variante="secundario" :cargando="cambiando" @click="alternarArchivo">
            <BaseIcono nombre="archivo" class="size-4" />
            {{ proveedor.archivado ? 'Reactivar' : 'Archivar' }}
          </BaseBoton>
        </div>
      </header>

      <SelloCifrado class="mb-4" />

      <div class="grid gap-4 lg:grid-cols-2">
        <section class="rounded-[16px] border border-borde bg-white p-5 sm:p-6">
          <h2 class="mb-4 flex items-center gap-2 text-[15px] font-extrabold">
            <BaseIcono nombre="billetera" class="size-4 text-acento" />
            Billetera digital
          </h2>
          <div v-if="proveedor.billetera" class="flex items-center justify-between gap-3">
            <div>
              <p class="text-[12px] font-bold text-secundario">
                {{ BILLETERAS[proveedor.billetera.tipo] }}
              </p>
              <p class="text-[22px] font-extrabold tracking-[-0.01em] tabular-nums">
                {{ celular(proveedor.billetera.numero) }}
              </p>
            </div>
            <BaseBoton
              variante="secundario"
              @click="copiar('billetera', proveedor.billetera.numero)"
            >
              <BaseIcono :nombre="copiado === 'billetera' ? 'check' : 'copiar'" class="size-4" />
              {{ copiado === 'billetera' ? 'Copiado' : 'Copiar' }}
            </BaseBoton>
          </div>
          <p v-else class="text-[13px] text-secundario">Sin billetera registrada.</p>
        </section>

        <section class="rounded-[16px] border border-borde bg-white p-5 sm:p-6">
          <h2 class="mb-4 flex items-center gap-2 text-[15px] font-extrabold">
            <BaseIcono nombre="banco" class="size-4 text-acento" />
            Cuenta bancaria
          </h2>
          <dl v-if="proveedor.cuenta" class="flex flex-col gap-3">
            <div class="flex items-center justify-between gap-3">
              <div>
                <dt class="text-[12px] font-bold text-secundario">
                  {{ proveedor.cuenta.banco }}, {{ TIPOS_CUENTA[proveedor.cuenta.tipo] }} en
                  {{ MONEDAS[proveedor.cuenta.moneda].toLowerCase() }}
                </dt>
                <dd class="text-[18px] font-extrabold tabular-nums">
                  {{ proveedor.cuenta.numero }}
                </dd>
              </div>
              <BaseBoton variante="secundario" @click="copiar('cuenta', proveedor.cuenta.numero)">
                <BaseIcono :nombre="copiado === 'cuenta' ? 'check' : 'copiar'" class="size-4" />
                {{ copiado === 'cuenta' ? 'Copiado' : 'Copiar' }}
              </BaseBoton>
            </div>
            <div v-if="proveedor.cuenta.cci" class="flex items-center justify-between gap-3">
              <div>
                <dt class="text-[12px] font-bold text-secundario">CCI</dt>
                <dd class="text-[15px] font-bold tabular-nums">{{ proveedor.cuenta.cci }}</dd>
              </div>
              <BaseBoton variante="secundario" @click="copiar('cci', proveedor.cuenta.cci)">
                <BaseIcono :nombre="copiado === 'cci' ? 'check' : 'copiar'" class="size-4" />
                {{ copiado === 'cci' ? 'Copiado' : 'Copiar' }}
              </BaseBoton>
            </div>
          </dl>
          <p v-else class="text-[13px] text-secundario">Sin cuenta registrada.</p>
        </section>

        <section class="rounded-[16px] border border-borde bg-white p-5 sm:p-6 lg:col-span-2">
          <h2 class="mb-4 flex items-center gap-2 text-[15px] font-extrabold">
            <BaseIcono nombre="persona" class="size-4 text-acento" />
            Contacto
          </h2>
          <dl class="grid gap-x-6 gap-y-3 text-[13px] sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <dt class="text-[12px] font-bold text-secundario">Nombre comercial</dt>
              <dd>{{ proveedor.nombre_comercial ?? '—' }}</dd>
            </div>
            <div>
              <dt class="text-[12px] font-bold text-secundario">Persona de contacto</dt>
              <dd>{{ proveedor.contacto ?? '—' }}</dd>
            </div>
            <div>
              <dt class="text-[12px] font-bold text-secundario">Teléfono</dt>
              <dd class="tabular-nums">{{ proveedor.telefono ?? '—' }}</dd>
            </div>
            <div>
              <dt class="text-[12px] font-bold text-secundario">Correo</dt>
              <dd class="break-all">{{ proveedor.correo ?? '—' }}</dd>
            </div>
            <div class="sm:col-span-2 lg:col-span-3">
              <dt class="text-[12px] font-bold text-secundario">Dirección</dt>
              <dd>{{ proveedor.direccion ?? '—' }}</dd>
            </div>
            <div>
              <dt class="text-[12px] font-bold text-secundario">Mora por atraso</dt>
              <dd>
                {{ proveedor.mora_diaria ? `${tasa(proveedor.mora_diaria)} diario` : 'No cobra' }}
              </dd>
            </div>
          </dl>
          <p class="mt-4 text-[11px] text-secundario">
            Registrado el {{ formatearFecha(proveedor.creado_en.slice(0, 10)) }}.
          </p>
        </section>
      </div>
    </template>
  </section>
</template>
