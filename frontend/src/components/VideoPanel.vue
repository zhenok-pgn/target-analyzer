<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { api, token, type Session } from '../api'

const props = defineProps<{ sessionId: string }>()

type Source = 'camera' | 'file'
type Phase = 'idle' | 'opening' | 'preview' | 'starting' | 'streaming'

interface Point {
  pixel_x: number
  pixel_y: number
}

interface SessionDetails extends Session {
  profile_version_id: string
}

interface ProfileVersion {
  id: string
  sheet_width_mm: string | number
  sheet_height_mm: string | number
}

interface ProfileDetails {
  name: string
  versions: ProfileVersion[]
}

const corners = [
  'верхний левый',
  'верхний правый',
  'нижний правый',
  'нижний левый',
]

const source = ref<Source>('camera')
const phase = ref<Phase>('idle')
const file = ref<File | null>(null)
const player = ref<HTMLVideoElement | null>(null)
const preview = ref<HTMLCanvasElement | null>(null)

const points = ref<Point[]>([])
const sheet = ref<ProfileVersion | null>(null)
const profileName = ref('')
const loadingProfile = ref(false)
const received = ref(0)
const brightness = ref<number | null>(null)
const error = ref('')
const notice = ref('')

const canPrepare = computed(() =>
  phase.value === 'idle'
  && !!sheet.value
  && (source.value === 'camera' || !!file.value),
)

let generation = 0
let media: MediaStream | null = null
let objectUrl: string | null = null
let socket: WebSocket | null = null
let referenceFrame: HTMLCanvasElement | null = null
let calibrationSaved = false
let timer: number | undefined

function messageOf(cause: unknown) {
  return cause instanceof Error ? cause.message : 'Не удалось выполнить операцию.'
}

async function loadProfile() {
  loadingProfile.value = true
  error.value = ''

  try {
    const [session, profiles] = await Promise.all([
      api<SessionDetails>(`/sessions/${props.sessionId}`),
      api<ProfileDetails[]>('/profiles'),
    ])

    for (const profile of profiles) {
      const version = profile.versions.find(v => v.id === session.profile_version_id)
      if (version) {
        sheet.value = version
        profileName.value = profile.name
        return
      }
    }

    throw new Error('Не найдена версия профиля, указанная в сессии.')
  } catch (cause) {
    error.value = messageOf(cause)
  } finally {
    loadingProfile.value = false
  }
}

function stop(message = '') {
  generation++
  window.clearTimeout(timer)

  const previous = socket
  socket = null
  if (previous) {
    previous.onopen = null
    previous.onmessage = null
    previous.onclose = null
    previous.onerror = null
    previous.close()
  }

  if (media) {
    for (const track of media.getTracks()) {
      track.onended = null
      track.stop()
    }
    media = null
  }

  const video = player.value
  if (video) {
    video.onloadeddata = null
    video.onerror = null
    video.pause()
    video.srcObject = null
    video.removeAttribute('src')
    video.load()
  }

  if (objectUrl) URL.revokeObjectURL(objectUrl)
  objectUrl = null

  referenceFrame = null
  calibrationSaved = false
  points.value = []
  phase.value = 'idle'
  notice.value = message
}

function fail(message: string) {
  stop()
  error.value = message
}

function deadline(attempt: number, message: string) {
  window.clearTimeout(timer)
  timer = window.setTimeout(() => {
    if (attempt === generation) fail(message)
  }, 15_000)
}

function chooseFile(event: Event) {
  const input = event.target as HTMLInputElement
  file.value = input.files?.[0] ?? null
  error.value = ''
  notice.value = ''
}

function drawReference() {
  const canvas = preview.value
  const frame = referenceFrame
  if (!canvas || !frame) return

  canvas.width = frame.width
  canvas.height = frame.height
  const ctx = canvas.getContext('2d')
  if (!ctx) throw new Error('Не удалось показать опорный кадр.')

  ctx.drawImage(frame, 0, 0)

  const radius = Math.max(6, Math.min(frame.width, frame.height) / 60)
  ctx.font = `bold ${Math.round(radius * 1.4)}px sans-serif`
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'

  points.value.forEach((point, index) => {
    ctx.beginPath()
    ctx.arc(point.pixel_x, point.pixel_y, radius, 0, Math.PI * 2)
    ctx.fillStyle = '#212529'
    ctx.fill()
    ctx.lineWidth = Math.max(2, radius / 6)
    ctx.strokeStyle = '#fff'
    ctx.stroke()
    ctx.fillStyle = '#fff'
    ctx.fillText(String(index + 1), point.pixel_x, point.pixel_y)
  })
}

async function prepare() {
  const video = player.value
  if (!video || !canPrepare.value) return

  const attempt = ++generation
  error.value = ''
  notice.value = ''
  received.value = 0
  brightness.value = null
  phase.value = 'opening'

  video.onerror = () => {
    if (attempt === generation) {
      fail('Браузер не смог открыть источник. Для файла проверьте формат и кодек.')
    }
  }

  video.onloadeddata = () => {
    if (attempt !== generation || phase.value !== 'opening') return

    try {
      const frame = document.createElement('canvas')
      frame.width = video.videoWidth
      frame.height = video.videoHeight

      const ctx = frame.getContext('2d')
      if (!ctx || !frame.width || !frame.height) {
        throw new Error('Источник не вернул изображение.')
      }

      ctx.drawImage(video, 0, 0)
      referenceFrame = frame
      drawReference()

      window.clearTimeout(timer)
      video.onloadeddata = null
      phase.value = 'preview'
    } catch (cause) {
      if (attempt === generation) fail(messageOf(cause))
    }
  }

  try {
    if (source.value === 'file') {
      const selected = file.value
      if (!selected) throw new Error('Выберите видеофайл.')

      objectUrl = URL.createObjectURL(selected)
      deadline(attempt, 'Не удалось получить первый кадр файла.')
      video.src = objectUrl
      video.load()
      return
    }

    if (!navigator.mediaDevices?.getUserMedia) {
      throw new Error('Для камеры откройте приложение через HTTPS или localhost.')
    }

    const stream = await navigator.mediaDevices.getUserMedia({
      audio: false,
      video: { width: { ideal: 1280 }, height: { ideal: 720 } },
    })

    if (attempt !== generation) {
      stream.getTracks().forEach(track => track.stop())
      return
    }

    media = stream
    for (const track of stream.getVideoTracks()) {
      track.onended = () => {
        if (attempt === generation) fail('Камера отключена устройством.')
      }
    }

    deadline(attempt, 'Камера не вернула кадр.')
    video.srcObject = stream
    await video.play()
  } catch (cause) {
    if (attempt === generation) fail(messageOf(cause))
  }
}

function markCorner(event: MouseEvent) {
  const canvas = preview.value
  if (!canvas || phase.value !== 'preview' || points.value.length >= 4) return

  const rect = canvas.getBoundingClientRect()
  if (!rect.width || !rect.height) return

  const x = Math.round((event.clientX - rect.left) * canvas.width / rect.width)
  const y = Math.round((event.clientY - rect.top) * canvas.height / rect.height)

  points.value.push({
    pixel_x: Math.max(0, Math.min(canvas.width - 1, x)),
    pixel_y: Math.max(0, Math.min(canvas.height - 1, y)),
  })

  calibrationSaved = false
  error.value = ''
  drawReference()
}

function undoCorner() {
  if (phase.value !== 'preview') return
  points.value.pop()
  calibrationSaved = false
  error.value = ''
  drawReference()
}

function connect(attempt: number, video: HTMLVideoElement) {
  const url = new URL(`/api/v1/sessions/${props.sessionId}/stream`, location.href)
  url.protocol = location.protocol === 'https:' ? 'wss:' : 'ws:'

  const canvas = document.createElement('canvas')
  const ctx = canvas.getContext('2d')
  if (!ctx) throw new Error('Не удалось подготовить отправку кадров.')

  const ws = new WebSocket(url)
  socket = ws
  deadline(attempt, 'Сервер не подтвердил подключение.')

  function sendFrame() {
    if (attempt !== generation || ws.readyState !== WebSocket.OPEN || !ctx) return

    if (source.value === 'file' && video.ended) {
      stop('Видео закончилось. Передача остановлена.')
      return
    }

    const frame = referenceFrame
    if (!frame || video.videoWidth !== frame.width || video.videoHeight !== frame.height) {
      fail('Размер кадра изменился. Получите новый опорный кадр.')
      return
    }

    try {
      if (canvas.width !== frame.width || canvas.height !== frame.height) {
        canvas.width = frame.width
        canvas.height = frame.height
      }

      ctx.drawImage(video, 0, 0)
      deadline(attempt, 'Сервер не подтвердил получение кадра.')

      canvas.toBlob(blob => {
        if (attempt !== generation || ws.readyState !== WebSocket.OPEN) return
        if (!blob) {
          fail('Не удалось закодировать кадр.')
          return
        }
        try {
          ws.send(blob)
        } catch {
          fail('Не удалось отправить кадр.')
        }
      }, 'image/jpeg', 0.8)
    } catch (cause) {
      fail(messageOf(cause))
    }
  }

  ws.onopen = () => {
    if (attempt === generation) ws.send(JSON.stringify({ access_token: token.value }))
  }

  ws.onmessage = async event => {
    if (attempt !== generation) return

    try {
      const data = JSON.parse(event.data)

      if (data.type === 'ready') {
        deadline(attempt, 'Не удалось запустить воспроизведение.')
        await video.play()
        if (attempt !== generation) return
        phase.value = 'streaming'
        sendFrame()
      } else if (data.type === 'frame_received') {
        received.value = data.frame_number
        brightness.value = typeof data.mean_brightness === 'number'
          ? data.mean_brightness
          : null
        window.clearTimeout(timer)
        timer = window.setTimeout(sendFrame, 100)
      } else if (data.type === 'error') {
        fail('Сервер отклонил кадр.')
      }
    } catch (cause) {
      if (attempt === generation) fail(messageOf(cause))
    }
  }

  ws.onerror = () => {
    if (attempt === generation) fail('Не удалось установить WebSocket-соединение.')
  }

  ws.onclose = event => {
    if (attempt !== generation) return
    fail(event.code === 1008
      ? 'Сервер закрыл соединение. Проверьте авторизацию и состояние сессии.'
      : `Соединение закрыто. Код ${event.code}.`)
  }
}

async function start() {
  const video = player.value
  if (!video || phase.value !== 'preview' || points.value.length !== 4) return

  const attempt = generation
  phase.value = 'starting'
  error.value = ''

  try {
    const path = `/sessions/${props.sessionId}`
    const session = await api<Session>(path)
    if (attempt !== generation) return

    if (!['created', 'processing'].includes(session.status)) {
      throw new Error('Эта сессия уже закрыта.')
    }

    if (!calibrationSaved) {
      await api(`${path}/calibrations`, {
        method: 'POST',
        body: { points: points.value.map(point => ({ ...point })) },
      })
      if (attempt !== generation) return
      calibrationSaved = true
    }

    if (session.status === 'created') {
      await api(`${path}/start`, { method: 'POST' })
      if (attempt !== generation) return
    }

    connect(attempt, video)
  } catch (cause) {
    if (attempt !== generation) return
    phase.value = 'preview'
    error.value = messageOf(cause)
  }
}

onMounted(loadProfile)
onBeforeUnmount(() => stop())
</script>

<template>
  <section class="card">
    <div class="card-body">
      <h2 class="h5 mb-3">Видеопоток</h2>

      <p v-if="sheet" class="text-body-secondary small">
        {{ profileName }} · лист {{ Number(sheet.sheet_width_mm) }} ×
        {{ Number(sheet.sheet_height_mm) }} мм
      </p>
      <p v-else-if="loadingProfile" role="status">Загружаем размеры листа…</p>
      <button v-else class="btn btn-outline-secondary mb-3" @click="loadProfile">
        Повторить загрузку профиля
      </button>

      <fieldset :disabled="phase !== 'idle'" class="mb-3">
        <legend class="fs-6">Источник</legend>

        <label class="form-check form-check-inline">
          <input v-model="source" class="form-check-input" type="radio" value="camera" />
          <span class="form-check-label">Камера</span>
        </label>

        <label class="form-check form-check-inline">
          <input v-model="source" class="form-check-input" type="radio" value="file" />
          <span class="form-check-label">Видеофайл</span>
        </label>

        <label v-show="source === 'file'" class="d-block mt-2">
          Выберите видео
          <input class="form-control mt-1" type="file" accept="video/*" @change="chooseFile" />
        </label>
      </fieldset>

      <video
        v-show="phase === 'streaming'"
        ref="player"
        class="w-100 rounded bg-dark"
        muted
        playsinline
        preload="auto"
        aria-label="Передаваемое видео"
      ></video>

      <div v-show="phase === 'preview' || phase === 'starting'">
        <p v-if="points.length < 4" class="mb-2">
          Укажите {{ corners[points.length] }} угол бумажного листа.
        </p>
        <p v-else class="mb-2">
          Отмечены четыре угла листа. Проверьте порядок и нажмите «Начать».
        </p>

        <canvas
          ref="preview"
          class="d-block img-fluid rounded"
          aria-label="Опорный кадр для выбора углов листа"
          @click="markCorner"
        ></canvas>
      </div>

      <div class="d-flex flex-wrap gap-2 mt-3">
        <button
          v-if="phase === 'idle'"
          class="btn btn-dark"
          :disabled="!canPrepare"
          @click="prepare"
        >
          Получить опорный кадр
        </button>

        <template v-if="phase === 'preview'">
          <button class="btn btn-dark" :disabled="points.length !== 4" @click="start">
            Начать
          </button>
          <button class="btn btn-outline-secondary" :disabled="!points.length" @click="undoCorner">
            Отменить точку
          </button>
        </template>

        <button
          v-if="phase === 'preview' || phase === 'opening'"
          class="btn btn-outline-secondary"
          @click="stop()"
        >
          Выбрать другой кадр или источник
        </button>

        <button
          v-if="phase === 'streaming'"
          class="btn btn-outline-secondary"
          @click="stop('Передача остановлена.')"
        >
          Остановить передачу
        </button>
      </div>

      <p v-if="phase === 'opening'" class="mt-2 mb-0" role="status">
        Получаем изображение…
      </p>
      <p v-if="phase === 'starting'" class="mt-2 mb-0" role="status">
        Подготавливаем сессию…
      </p>
      <p v-if="received" class="text-body-secondary small mt-2 mb-0">
        Принято кадров: {{ received }}
        <span v-if="brightness !== null"> · Средняя яркость: {{ brightness.toFixed(1) }}</span>
      </p>
      <p v-if="notice" class="mt-2 mb-0" role="status">{{ notice }}</p>
      <p v-if="error" class="alert alert-secondary mt-3 mb-0" role="alert">{{ error }}</p>
    </div>
  </section>
</template>