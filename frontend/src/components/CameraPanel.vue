<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { token } from '../api'

const props = defineProps<{ sessionId: string }>()

type Source = 'camera' | 'file'
type State = 'off' | 'opening' | 'connecting' | 'online'

const source = ref<Source>('camera')
const state = ref<State>('off')
const video = ref<HTMLVideoElement | null>(null)
const file = ref<File | null>(null)

const received = ref(0)
const brightness = ref<number | null>(null)
const error = ref('')
const notice = ref('')

const active = computed(() => state.value !== 'off')
const statusText = computed(() => {
  switch (state.value) {
    case 'opening':
      return source.value === 'camera' ? 'Открываем камеру…' : 'Открываем видео…'
    case 'connecting':
      return 'Подключаемся к серверу…'
    case 'online':
      return 'Передача кадров'
    default:
      return notice.value
  }
})

let generation = 0
let socket: WebSocket | null = null
let media: MediaStream | null = null
let fileUrl: string | null = null
let timer: number | undefined

function stop(message = '') {
  generation++
  window.clearTimeout(timer)

  const ws = socket
  socket = null
  ws?.close()

  if (media) {
    for (const track of media.getTracks()) {
      track.onended = null
      track.stop()
    }
    media = null
  }

  const player = video.value
  if (player) {
    player.onerror = null
    player.pause()
    player.srcObject = null
    player.removeAttribute('src')
    player.load()
  }

  if (fileUrl) {
    URL.revokeObjectURL(fileUrl)
    fileUrl = null
  }

  state.value = 'off'
  notice.value = message
}

function fail(message: string) {
  stop()
  error.value = message
}

function selectFile(event: Event) {
  const input = event.target as HTMLInputElement
  file.value = input.files?.[0] ?? null
  clearResult()
}

function clearResult() {
  error.value = ''
  notice.value = ''
  received.value = 0
  brightness.value = null
}

async function start() {
  const player = video.value
  if (!player || active.value) return

  clearResult()

  if (source.value === 'file' && !file.value) {
    error.value = 'Выберите видеофайл.'
    return
  }

  const attempt = ++generation
  state.value = 'opening'

  function isCurrent() {
    return attempt === generation
  }

  function setDeadline(message: string) {
    window.clearTimeout(timer)
    timer = window.setTimeout(() => {
      if (isCurrent()) fail(message)
    }, 15_000)
  }

  try {
    if (source.value === 'camera') {
      if (!navigator.mediaDevices?.getUserMedia) {
        throw new Error('Для камеры откройте приложение через HTTPS или localhost.')
      }

      const stream = await navigator.mediaDevices.getUserMedia({
        audio: false,
        video: { width: { ideal: 1280 }, height: { ideal: 720 } },
      })

      if (!isCurrent()) {
        stream.getTracks().forEach(track => track.stop())
        return
      }

      media = stream
      player.srcObject = stream

      for (const track of stream.getVideoTracks()) {
        track.onended = () => {
          if (isCurrent()) fail('Камера отключена устройством.')
        }
      }
    } else {
      const selected = file.value
      if (!selected) throw new Error('Выберите видеофайл.')

      fileUrl = URL.createObjectURL(selected)
      player.src = fileUrl
      player.load()
    }

    player.onerror = () => {
      if (isCurrent()) {
        fail('Браузер не смог прочитать видео. Проверьте формат и кодек файла.')
      }
    }

    const canvas = document.createElement('canvas')
    const context = canvas.getContext('2d')
    if (!context) throw new Error('Не удалось подготовить захват кадров.')

    const url = new URL(`/api/v1/sessions/${props.sessionId}/stream`, location.href)
    url.protocol = location.protocol === 'https:' ? 'wss:' : 'ws:'

    const ws = new WebSocket(url)
    socket = ws
    state.value = 'connecting'
    setDeadline('Сервер не подтвердил подключение.')

    function sendFrame() {
      if (!isCurrent() || ws.readyState !== WebSocket.OPEN || !player || !context) {
        return
      }

      // Проверяем окончание после подтверждения предыдущего кадра.
      if (source.value === 'file' && player.ended) {
        stop('Воспроизведение завершено.')
        return
      }

      const width = player.videoWidth
      const height = player.videoHeight
      if (!width || !height) {
        fail('Источник не вернул изображение.')
        return
      }

      if (canvas.width !== width || canvas.height !== height) {
        canvas.width = width
        canvas.height = height
      }

      try {
        context.drawImage(player, 0, 0)
        setDeadline('Сервер не подтвердил получение кадра.')

        canvas.toBlob(blob => {
          if (!isCurrent() || ws.readyState !== WebSocket.OPEN) return
          if (!blob) {
            fail('Не удалось закодировать кадр.')
            return
          }

          ws.send(blob)
        }, 'image/jpeg', 0.8)
      } catch {
        fail('Не удалось прочитать текущий кадр.')
      }
    }

    ws.onopen = () => {
      if (isCurrent()) {
        ws.send(JSON.stringify({ access_token: token.value }))
      }
    }

    ws.onmessage = async event => {
      if (!isCurrent()) return

      try {
        const message = JSON.parse(event.data)

        if (message.type === 'ready') {
          // Файл начинает воспроизводиться только после готовности сервера.
          setDeadline('Источник не начал воспроизведение.')
          await player.play()
          if (!isCurrent()) return

          state.value = 'online'
          sendFrame()
          return
        }

        if (message.type === 'frame_received') {
          received.value = message.frame_number

          const value = message.mean_brightness
          brightness.value =
            typeof value === 'number' && Number.isFinite(value) ? value : null

          window.clearTimeout(timer)
          timer = window.setTimeout(sendFrame, 100)
          return
        }

        if (message.type === 'error') {
          fail('Сервер отклонил кадр.')
        }
      } catch {
        if (isCurrent()) fail('Не удалось начать воспроизведение или обработать ответ сервера.')
      }
    }

    ws.onerror = () => {
      if (isCurrent()) fail('Не удалось установить связь с сервером.')
    }

    ws.onclose = event => {
      if (!isCurrent()) return

      if (event.code === 1008) {
        fail('Сервер закрыл соединение. Проверьте вход и состояние сессии.')
      } else if (event.code === 1009) {
        fail('Кадр превышает допустимый размер. Выберите меньшее разрешение.')
      } else {
        fail('Соединение с сервером закрыто.')
      }
    }
  } catch (cause) {
    if (!isCurrent()) return

    if (cause instanceof DOMException && cause.name === 'NotAllowedError') {
      fail('Разрешите доступ к камере в настройках браузера.')
    } else {
      fail(cause instanceof Error ? cause.message : 'Не удалось открыть источник.')
    }
  }
}

onBeforeUnmount(() => stop())
</script>

<template>
  <section class="card">
    <div class="card-body">
      <h2 class="h5 mb-3">Видеопоток</h2>

      <fieldset class="mb-3" :disabled="active">
        <legend class="form-label fs-6">Источник</legend>

        <div class="form-check form-check-inline">
          <input
            id="source-camera"
            v-model="source"
            class="form-check-input"
            type="radio"
            name="video-source"
            value="camera"
            @change="clearResult"
          />
          <label for="source-camera" class="form-check-label">Камера</label>
        </div>

        <div class="form-check form-check-inline">
          <input
            id="source-file"
            v-model="source"
            class="form-check-input"
            type="radio"
            name="video-source"
            value="file"
            @change="clearResult"
          />
          <label for="source-file" class="form-check-label">Тестовое видео</label>
        </div>
      </fieldset>

      <div v-show="source === 'file'" class="mb-3">
        <label for="test-video" class="form-label">Видеофайл</label>
        <input
          id="test-video"
          class="form-control"
          type="file"
          accept="video/*"
          :disabled="active"
          @change="selectFile"
        />
      </div>

      <div class="ratio ratio-16x9 bg-dark rounded overflow-hidden">
        <video
          ref="video"
          muted
          playsinline
          class="object-fit-contain"
          aria-label="Предпросмотр видеопотока"
        ></video>
      </div>

      <div class="d-flex flex-wrap gap-3 align-items-center mt-3">
        <button
          v-if="!active"
          class="btn btn-dark"
          :disabled="source === 'file' && !file"
          @click="start"
        >
          {{ source === 'camera' ? 'Включить камеру' : 'Запустить видео' }}
        </button>

        <button v-else class="btn btn-outline-secondary" @click="stop('Передача остановлена.')">
          Остановить
        </button>

        <span class="text-body-secondary small" role="status">{{ statusText }}</span>
      </div>

      <dl v-if="received > 0" class="row g-2 small mt-3 mb-0">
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