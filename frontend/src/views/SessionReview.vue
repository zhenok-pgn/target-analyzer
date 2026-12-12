<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'

import { api, signOut, token } from '../api'
import ShotEditor from './ShotEditor.vue'

const props = defineProps<{ sessionId: string }>()
const path = `/sessions/${props.sessionId}/recording`

const total = ref(0)
const number = ref(0)
const imageUrl = ref('')
const loading = ref(true)
const busy = ref(false)
const playing = ref(false)
const error = ref('')

let disposed = false
let controller: AbortController | null = null

function clearImage() {
  if (imageUrl.value) URL.revokeObjectURL(imageUrl.value)
  imageUrl.value = ''
}

async function loadRecording() {
  loading.value = true
  error.value = ''

  try {
    const result = await api<{ frame_count: number }>(path)
    if (disposed) return

    total.value = result.frame_count
    if (total.value > 0) await showFrame(1)
  } catch (cause) {
    if (!disposed) {
      error.value = cause instanceof Error ? cause.message : 'Не удалось открыть запись.'
    }
  } finally {
    if (!disposed) loading.value = false
  }
}

async function showFrame(target: number): Promise<boolean> {
  if (busy.value || target < 1 || target > total.value) return false

  const request = new AbortController()
  controller = request
  busy.value = true
  error.value = ''
  const bearer = token.value

  try {
    const response = await fetch(`/api/v1${path}/frames/${target}`, {
      headers: { Authorization: `Bearer ${bearer}` },
      signal: request.signal,
    })

    if (response.status === 401) {
      if (bearer && token.value === bearer) signOut()
      throw new Error('Срок входа истёк. Войдите снова.')
    }

    if (!response.ok) {
      const payload = await response.json().catch(() => null)
      throw new Error(
        typeof payload?.detail === 'string'
          ? payload.detail
          : `Не удалось получить кадр (HTTP ${response.status}).`,
      )
    }

    const blob = await response.blob()
    if (disposed || request.signal.aborted) return false

    const previousUrl = imageUrl.value
    imageUrl.value = URL.createObjectURL(blob)
    number.value = target
    if (previousUrl) URL.revokeObjectURL(previousUrl)

    return true
  } catch (cause) {
    if (!disposed && !request.signal.aborted) {
      error.value = cause instanceof Error
        ? cause.message
        : 'Не удалось обработать кадр.'
    }
    return false
  } finally {
    if (controller === request) controller = null
    if (!disposed) busy.value = false
  }
}

async function play() {
  if (playing.value || busy.value || !total.value) return

  playing.value = true
  try {
    let next = number.value >= total.value ? 1 : number.value + 1

    while (playing.value && !disposed && next <= total.value) {
      if (!await showFrame(next)) break
      next += 1
    }
  } finally {
    playing.value = false
  }
}

function pause() {
  playing.value = false
  controller?.abort()
}

onMounted(loadRecording)

onBeforeUnmount(() => {
  disposed = true
  pause()
  clearImage()
})
</script>

<template>
  <ShotEditor :session-id="sessionId" />

  <section class="card card-body mt-3 gap-3">
    <h2 class="h5 mb-0">Распознавание на записи</h2>

    <p v-if="error" class="alert alert-secondary mb-0" role="alert">
      {{ error }}
    </p>

    <p v-if="loading" class="mb-0" role="status">
      Открываем запись и готовим первый кадр…
    </p>

    <template v-else-if="total > 0">
      <img
        v-if="imageUrl"
        :src="imageUrl"
        :alt="`Кадр ${number} с результатом распознавания`"
        class="img-fluid align-self-center"
      />

      <div class="d-flex flex-wrap gap-2 align-items-center">
        <button
          v-if="playing"
          type="button"
          class="btn btn-dark"
          @click="pause"
        >
          Пауза
        </button>

        <button
          v-else
          type="button"
          class="btn btn-dark"
          :disabled="busy"
          @click="play"
        >
          {{ number >= total ? 'Сначала' : 'Воспроизвести' }}
        </button>

        <button
          type="button"
          class="btn btn-outline-secondary"
          :disabled="playing || busy || number <= 1"
          @click="showFrame(number - 1)"
        >
          Назад
        </button>

        <button
          type="button"
          class="btn btn-outline-secondary"
          :disabled="playing || busy || number >= total"
          @click="showFrame(number + 1)"
        >
          {{ number === 0 ? 'Загрузить первый кадр' : 'Далее' }}
        </button>

        <span class="text-body-secondary">
          Кадр {{ number }} из {{ total }}
        </span>
      </div>
    </template>

    <button
      v-else-if="error"
      type="button"
      class="btn btn-outline-secondary align-self-start"
      @click="loadRecording"
    >
      Повторить загрузку
    </button>

    <p v-else class="mb-0 text-body-secondary">
      Для этой сессии нет сохранённых кадров.
    </p>
  </section>
</template>