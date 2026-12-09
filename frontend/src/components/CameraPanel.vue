<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { token } from '../api'

const props = defineProps<{ sessionId: string }>()
const video = ref<HTMLVideoElement | null>(null)
const state = ref<'off' | 'opening' | 'connecting' | 'online'>('off')
const error = ref('')
const received = ref(0)
const brightness = ref<number | null>(null)

const labels = {
  off: 'Камера выключена',
  opening: 'Запрашиваем камеру…',
  connecting: 'Камера включена. Подключаемся к серверу…',
  online: 'Камера подключена к серверу',
}
const label = computed(() => labels[state.value])

let generation = 0
let stream: MediaStream | null = null
let socket: WebSocket | null = null
let timer: number | undefined

function stop() {
  generation++
  window.clearTimeout(timer)
  const previous = socket
  socket = null
  previous?.close()
  stream?.getTracks().forEach(track => track.stop())
  stream = null
  if (video.value) video.value.srcObject = null
  state.value = 'off'
}

function fail(message: string) {
  stop()
  error.value = message
}

async function start() {
  if (state.value !== 'off') return
  const attempt = ++generation
  error.value = ''
  received.value = 0
  brightness.value = null
  state.value = 'opening'

  try {
    if (!navigator.mediaDevices?.getUserMedia) {
      throw new Error('Камера недоступна. Откройте приложение через HTTPS или localhost.')
    }

    const media = await navigator.mediaDevices.getUserMedia({
      audio: false,
      video: { width: { ideal: 1280 }, height: { ideal: 720 } },
    })

    // Пользователь мог уйти со страницы, пока браузер запрашивал разрешение.
    if (attempt !== generation) {
      media.getTracks().forEach(track => track.stop())
      return
    }

    stream = media
    const player = video.value
    if (!player) throw new Error('Не удалось открыть область просмотра.')
    player.srcObject = media
    await player.play()
    if (attempt !== generation) return

    media.getVideoTracks()[0]?.addEventListener('ended', () => {
      if (attempt === generation) fail('Камера отключена устройством.')
    }, { once: true })

    state.value = 'connecting'
    const url = new URL(`/api/v1/sessions/${props.sessionId}/stream`, location.href)
    url.protocol = location.protocol === 'https:' ? 'wss:' : 'ws:'

    const ws = new WebSocket(url)
    socket = ws
    const canvas = document.createElement('canvas')
    const context = canvas.getContext('2d')
    if (!context) throw new Error('Браузер не поддерживает захват кадров.')

    function setDeadline() {
      window.clearTimeout(timer)
      timer = window.setTimeout(() => {
        if (attempt === generation) fail('Сервер не ответил. Подключите камеру повторно.')
      }, 15000)
    }

    function sendFrame() {
      if (attempt !== generation || ws.readyState !== WebSocket.OPEN) return
      if (!player || !context || !player.videoWidth || !player.videoHeight) {
        fail('Камера не вернула изображение.')
        return
      }

      if (canvas.width !== player.videoWidth || canvas.height !== player.videoHeight) {
        canvas.width = player.videoWidth
        canvas.height = player.videoHeight
      }
      context.drawImage(player, 0, 0)
      setDeadline()
      canvas.toBlob(blob => {
        if (attempt !== generation || ws.readyState !== WebSocket.OPEN) return
        if (!blob) {
          fail('Не удалось подготовить кадр.')
          return
        }
        ws.send(blob)
      }, 'image/jpeg', 0.8)
    }

    setDeadline()
    ws.onopen = () => {
      if (attempt === generation) ws.send(JSON.stringify({ access_token: token.value }))
    }
    ws.onmessage = event => {
      if (attempt !== generation) return
      try {
        const message = JSON.parse(event.data)
        if (message.type === 'ready') {
          state.value = 'online'
          sendFrame()
        } else if (message.type === 'frame_received') {
          received.value = message.frame_number

          const value = message.mean_brightness
          brightness.value =
            typeof value === 'number' && Number.isFinite(value) ? value : null

          window.clearTimeout(timer)
          timer = window.setTimeout(sendFrame, 100)
        } else if (message.type === 'error') {
          fail('Сервер отклонил кадр. Остановлена передача.')
        }
      } catch {
        fail('Некорректный ответ сервера.')
      }
    }
    ws.onerror = () => {
      if (attempt === generation) fail('Не удалось установить связь с сервером.')
    }
    ws.onclose = event => {
      if (attempt !== generation) return
      fail(event.code === 1008
        ? 'Сервер закрыл соединение. Проверьте вход и состояние сессии.'
        : 'Соединение с сервером закрыто.')
    }
  } catch (cause) {
    if (attempt !== generation) return
    if (cause instanceof DOMException && cause.name === 'NotAllowedError') {
      fail('Разрешите доступ к камере в настройках браузера.')
    } else {
      fail(cause instanceof Error ? cause.message : 'Не удалось включить камеру.')
    }
  }
}

onBeforeUnmount(stop)
</script>

<template>
  <section class="card">
    <div class="card-body">
      <h2 class="h5">Камера</h2>
      <div class="ratio ratio-16x9 bg-dark rounded overflow-hidden">
        <video ref="video" muted autoplay playsinline class="object-fit-contain"
          aria-label="Изображение с камеры"></video>
      </div>

      <div class="d-flex flex-wrap gap-3 align-items-center mt-3">
        <button v-if="state === 'off'" class="btn btn-dark" @click="start">
          Включить камеру
        </button>
        <button v-else class="btn btn-outline-secondary" @click="stop">
          Остановить камеру
        </button>
        <span class="text-body-secondary small" role="status">{{ label }}</span>
      </div>
      <dl v-if="state === 'online'" class="row g-2 small mt-3 mb-0">
        <div class="col-12 col-sm-6">
          <dt class="text-body-secondary fw-normal">Принято кадров</dt>
          <dd class="mb-0">{{ received }}</dd>
        </div>

        <div class="col-12 col-sm-6">
          <dt class="text-body-secondary fw-normal">Средняя яркость</dt>
          <dd class="mb-0">
            {{ brightness === null ? '—' : `${brightness.toFixed(1)} / 255` }}
          </dd>
        </div>
      </dl>
      <p v-if="error" class="mt-2 mb-0" role="alert">{{ error }}</p>
    </div>
  </section>
</template>