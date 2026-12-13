<script setup lang="ts">
import {
  computed,
  onBeforeUnmount,
  onMounted,
  ref,
} from 'vue'

import {
  analyzeImages,
  getImageContent,
  getSessionImages,
  uploadImage,
  type ImageAnalysisRequest,
  type ImageAnalysisResult,
  type MediaAsset,
} from '../api/media'

const props = defineProps<{
  sessionId: string
}>()

type Role = 'reference' | 'current'

type ViewMode =
  | 'result'
  | 'mask'
  | 'aligned'
  | 'reference'
  | 'current'

interface ImageSlot {
  id: string
  file: File | null
  url: string
  name: string
}

function emptySlot(): ImageSlot {
  return {
    id: '',
    file: null,
    url: '',
    name: '',
  }
}

const roles: Role[] = [
  'reference',
  'current',
]

const labels: Record<Role, string> = {
  reference: 'Эталон (чистая мишень)',
  current: 'Снимок после стрельбы',
}

const viewModes: {
  id: ViewMode
  label: string
}[] = [
  {
    id: 'result',
    label: 'Результат',
  },
  {
    id: 'mask',
    label: 'Маска отличий',
  },
  {
    id: 'aligned',
    label: 'Совмещённый снимок',
  },
  {
    id: 'reference',
    label: 'Эталон',
  },
  {
    id: 'current',
    label: 'Снимок',
  },
]

const images = ref<Record<Role, ImageSlot>>({
  reference: emptySlot(),
  current: emptySlot(),
})

const assets = ref<MediaAsset[]>([])

// Необязательные поля хранятся строками: пустое значение
// означает «определить автоматически».
const mmPerPixel = ref('')
const bulletDiameter = ref('')

const minHoleDiameter = ref(2)
const maxHoleDiameter = ref(30)
const minIntensityDrop = ref(8)

const busy = ref(false)
const error = ref('')
const operation = ref('')

const result = ref<ImageAnalysisResult | null>(null)

const viewMode = ref<ViewMode>('result')

let disposed = false

function optionalPositive(
  value: string,
  max: number,
): number | null | undefined {
  // undefined — поле заполнено неверно, null — не задано.
  const text = value.trim().replace(',', '.')

  if (!text) return null

  const number = Number(text)

  return Number.isFinite(number) &&
    number > 0 &&
    number <= max
    ? number
    : undefined
}

const paramsValid = computed(() => (
  optionalPositive(mmPerPixel.value, 100) !== undefined &&
  optionalPositive(bulletDiameter.value, 50) !== undefined &&
  Number.isFinite(minHoleDiameter.value) &&
  Number.isFinite(maxHoleDiameter.value) &&
  minHoleDiameter.value > 0 &&
  maxHoleDiameter.value > minHoleDiameter.value &&
  maxHoleDiameter.value <= 200 &&
  Number.isFinite(minIntensityDrop.value) &&
  minIntensityDrop.value >= 0 &&
  minIntensityDrop.value <= 255
))

const canAnalyze = computed(() => {
  const reference = images.value.reference
  const current = images.value.current

  return (
    !busy.value &&
    !!(reference.file || reference.id) &&
    !!(current.file || current.id) &&
    paramsValid.value
  )
})

function pngUrl(base64: string) {
  return 'data:image/png;base64,' + base64
}

const displayedImage = computed(() => {
  if (viewMode.value === 'reference') {
    return images.value.reference.url
  }

  if (viewMode.value === 'current') {
    return images.value.current.url
  }

  if (!result.value) return ''

  if (viewMode.value === 'mask') {
    return pngUrl(result.value.mask_base64)
  }

  if (viewMode.value === 'aligned') {
    return pngUrl(result.value.aligned_base64)
  }

  return pngUrl(result.value.overlay_base64)
})

const alignmentLabels: Record<string, string> = {
  'border+features': 'рамка и точки',
  border: 'рамка',
  features: 'точки',
}

const metricRows = computed(() => {
  const data = result.value

  if (!data) return []

  const metrics = data.metrics

  const rows = [
    {
      label: 'Найдено пробоин',
      value: String(data.shots.length),
    },
  ]

  if (metrics) {
    rows.push(
      {
        label: 'СТП по X, мм',
        value: metrics.mean_x_mm.toFixed(2),
      },
      {
        label: 'СТП по Y, мм',
        value: metrics.mean_y_mm.toFixed(2),
      },
      {
        label: 'Смещение СТП, мм',
        value: metrics.displacement_mm.toFixed(2),
      },
      {
        label: 'Средний радиус, мм',
        value: metrics.mean_radius_mm.toFixed(2),
      },
      {
        label: 'R50, мм',
        value: metrics.r50_mm.toFixed(2),
      },
      {
        label: 'Наибольший разброс, мм',
        value: metrics.extreme_spread_mm.toFixed(2),
      },
      {
        label: 'σ по X / по Y, мм',
        value:
          `${metrics.std_x_mm.toFixed(2)} / ` +
          metrics.std_y_mm.toFixed(2),
      },
    )
  }

  rows.push(
    {
      label: 'Масштаб, мм/пикс.',
      value: data.mm_per_pixel.toFixed(4),
    },
    {
      label: 'Совмещение',
      value:
        alignmentLabels[data.alignment_method] ??
        data.alignment_method,
    },
  )

  return rows
})

function clearResult() {
  result.value = null
  error.value = ''
}

function clearPreview(role: Role) {
  const target = images.value[role]

  if (target.url) {
    URL.revokeObjectURL(target.url)
  }

  images.value[role] = emptySlot()
}

function chooseFile(
  event: Event,
  role: Role,
) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]

  if (!file) return

  input.value = ''

  clearResult()

  if (
    file.type !== 'image/jpeg' &&
    file.type !== 'image/png'
  ) {
    error.value = 'Поддерживаются JPEG и PNG.'
    return
  }

  if (file.size > 8 * 1024 * 1024) {
    error.value = 'Размер файла превышает 8 Мбайт.'
    return
  }

  clearPreview(role)

  images.value[role] = {
    id: '',
    file,
    url: URL.createObjectURL(file),
    name: file.name,
  }
}

async function loadAssets() {
  busy.value = true
  error.value = ''
  operation.value = 'Получение файлов сессии…'

  try {
    assets.value = await getSessionImages(
      props.sessionId,
    )
  } catch (cause) {
    error.value = cause instanceof Error
      ? cause.message
      : 'Не удалось получить файлы сессии.'
  } finally {
    busy.value = false
    operation.value = ''
  }
}

async function chooseSaved(
  event: Event,
  role: Role,
) {
  const select = event.target as HTMLSelectElement
  const id = select.value

  clearResult()

  if (!id) {
    clearPreview(role)
    return
  }

  const asset = assets.value.find(
    item => item.id === id,
  )

  if (!asset) return

  busy.value = true
  operation.value = 'Загрузка изображения…'

  try {
    const blob = await getImageContent(
      props.sessionId,
      id,
    )

    if (disposed) return

    clearPreview(role)

    images.value[role] = {
      id,
      file: null,
      url: URL.createObjectURL(blob),
      name: asset.original_filename ?? asset.id,
    }
  } catch (cause) {
    select.value = images.value[role].id

    error.value = cause instanceof Error
      ? cause.message
      : 'Не удалось открыть изображение.'
  } finally {
    busy.value = false
    operation.value = ''
  }
}

async function saveSlot(
  role: Role,
): Promise<string> {
  const target = images.value[role]

  if (target.id) {
    return target.id
  }

  if (!target.file) {
    throw new Error(
      'Изображение не выбрано.',
    )
  }

  const asset = await uploadImage(
    props.sessionId,
    target.file,
  )

  target.id = asset.id
  target.file = null

  assets.value.unshift(asset)

  return asset.id
}

async function analyze() {
  if (!canAnalyze.value) return

  busy.value = true
  error.value = ''
  result.value = null

  try {
    operation.value = 'Сохранение эталона…'

    const referenceId = await saveSlot(
      'reference',
    )

    if (disposed) return

    operation.value = 'Сохранение итогового изображения…'

    const currentId = await saveSlot(
      'current',
    )

    if (disposed) return

    const request: ImageAnalysisRequest = {
      reference_id: referenceId,
      current_id: currentId,
      min_hole_diameter_mm: minHoleDiameter.value,
      max_hole_diameter_mm: maxHoleDiameter.value,
      min_intensity_drop: minIntensityDrop.value,
    }

    const scale = optionalPositive(mmPerPixel.value, 100)
    const bullet = optionalPositive(bulletDiameter.value, 50)

    if (scale) request.mm_per_pixel = scale
    if (bullet) request.bullet_diameter_mm = bullet

    operation.value = 'Обработка изображений…'

    const response = await analyzeImages(
      props.sessionId,
      request,
    )

    if (disposed) return

    result.value = response
    viewMode.value = 'result'
  } catch (cause) {
    error.value = cause instanceof Error
      ? cause.message
      : 'Не удалось выполнить обработку.'
  } finally {
    busy.value = false
    operation.value = ''
  }
}

function removeSelection(role: Role) {
  clearPreview(role)
  clearResult()
}

function formatSize(bytes: number) {
  return (
    bytes / (1024 * 1024)
  ).toFixed(2) + ' Мбайт'
}

onMounted(loadAssets)

onBeforeUnmount(() => {
  disposed = true

  clearPreview('reference')
  clearPreview('current')
})
</script>

<template>
  <section class="card">
    <div class="card-body">
      <h2 class="h5 mb-3">
        Анализ изображений
      </h2>

      <p class="text-body-secondary">
        Метод обработки — совмещение снимка с эталоном,
        вычитание эталона и поиск пробоин.
      </p>

      <p class="small text-body-secondary">
        Загрузите снимок чистой мишени (эталон) и снимок той же
        мишени после стрельбы. Разрешение и ракурс могут
        отличаться, но лист должен быть виден целиком.
        Поддерживаются JPEG и PNG.
      </p>

      <fieldset :disabled="busy">
        <div class="row g-3">
          <div
            v-for="role in roles"
            :key="role"
            class="col-12 col-lg-6"
          >
            <div class="image-card">
              <h3 class="h6">
                {{ labels[role] }}
              </h3>

              <input
                type="file"
                accept="image/jpeg,image/png"
                class="form-control"
                :aria-label="labels[role]"
                @change="chooseFile($event, role)"
              />

              <template v-if="assets.length">
                <div
                  class="small text-body-secondary my-2"
                >
                  Или выбрать из файлов сессии
                </div>

                <select
                  class="form-select"
                  :aria-label="labels[role]"
                  :value="images[role].id"
                  @change="chooseSaved($event, role)"
                >
                  <option value="">
                    Выберите изображение
                  </option>

                  <option
                    v-for="asset in assets"
                    :key="asset.id"
                    :value="asset.id"
                  >
                    {{
                      asset.original_filename
                      || asset.id
                    }}
                    ·
                    {{ formatSize(asset.size_bytes) }}
                    ·
                    {{
                      new Date(
                        asset.uploaded_at
                      ).toLocaleString('ru-RU')
                    }}
                  </option>
                </select>
              </template>

              <div class="image-preview mt-3">
                <img
                  v-if="images[role].url"
                  :src="images[role].url"
                  :alt="labels[role]"
                />

                <span
                  v-else
                  class="text-body-secondary"
                >
                  Изображение не выбрано
                </span>
              </div>

              <template v-if="images[role].url">
                <div class="small mt-2 text-break">
                  {{ images[role].name }}
                </div>

                <div
                  v-if="images[role].id"
                  class="small text-success mt-1"
                >
                  Сохранено на сервере
                </div>

                <div
                  v-else
                  class="small text-body-secondary mt-1"
                >
                  Ожидает загрузки
                </div>

                <button
                  type="button"
                  class="btn btn-sm btn-outline-secondary mt-2"
                  @click="removeSelection(role)"
                >
                  Убрать из выбора
                </button>
              </template>
            </div>
          </div>
        </div>

        <details class="mt-4">
          <summary class="fw-semibold">
            Параметры обработки
          </summary>

          <div class="row g-3 mt-1">
            <div class="col-12 col-md-6">
              <label class="form-label">
                Масштаб эталона, мм на пиксель
              </label>

              <input
                v-model="mmPerPixel"
                class="form-control"
                type="text"
                inputmode="decimal"
                placeholder="Определить по рамке листа"
                @input="clearResult"
              />

              <div class="form-text">
                Нужен, только если рамка листа на эталоне
                не находится.
              </div>
            </div>

            <div class="col-12 col-md-6">
              <label class="form-label">
                Диаметр пули, мм
              </label>

              <input
                v-model="bulletDiameter"
                class="form-control"
                type="text"
                inputmode="decimal"
                placeholder="Калибр сессии"
                @input="clearResult"
              />
            </div>

            <div class="col-12 col-md-4">
              <label class="form-label">
                Мин. диаметр пробоины, мм
              </label>

              <input
                v-model.number="minHoleDiameter"
                class="form-control"
                type="number"
                min="0.1"
                step="0.5"
                @input="clearResult"
              />
            </div>

            <div class="col-12 col-md-4">
              <label class="form-label">
                Макс. диаметр пробоины, мм
              </label>

              <input
                v-model.number="maxHoleDiameter"
                class="form-control"
                type="number"
                min="1"
                max="200"
                step="0.5"
                @input="clearResult"
              />
            </div>

            <div class="col-12 col-md-4">
              <label class="form-label">
                Мин. перепад яркости
              </label>

              <input
                v-model.number="minIntensityDrop"
                class="form-control"
                type="number"
                min="0"
                max="255"
                @input="clearResult"
              />
            </div>
          </div>

          <div
            v-if="!paramsValid"
            class="text-danger small mt-2"
          >
            Проверьте значения параметров: максимальный диаметр
            должен быть больше минимального, масштаб и диаметр
            пули — положительными числами.
          </div>
        </details>

        <div class="d-flex flex-wrap gap-2 mt-4">
          <button
            type="button"
            class="btn btn-dark"
            :disabled="!canAnalyze"
            @click="analyze"
          >
            <span
              v-if="busy"
              class="spinner-border spinner-border-sm me-2"
            ></span>

            {{
              busy
                ? operation
                : result
                  ? 'Повторить анализ'
                  : 'Выполнить анализ'
            }}
          </button>

          <button
            type="button"
            class="btn btn-outline-secondary"
            @click="loadAssets"
          >
            Обновить список файлов
          </button>
        </div>
      </fieldset>

      <div
        v-if="error"
        role="alert"
        class="alert alert-danger mt-3 mb-0"
      >
        {{ error }}
      </div>

      <template v-if="result">
        <hr class="my-4" />

        <h2 class="h5 mb-3">
          Результат обработки
        </h2>

        <div class="d-flex flex-wrap gap-2 mb-3">
          <button
            v-for="item in viewModes"
            :key="item.id"
            type="button"
            class="btn btn-sm"
            :class="
              viewMode === item.id
                ? 'btn-dark'
                : 'btn-outline-secondary'
            "
            @click="viewMode = item.id"
          >
            {{ item.label }}
          </button>
        </div>

        <div class="row g-3">
          <div class="col-12 col-lg-8">
            <div class="result-container">
              <img
                :src="displayedImage"
                class="result-image"
                alt="Результат обработки"
              />
            </div>

            <div
              v-if="viewMode === 'result'"
              class="small text-body-secondary mt-2"
            >
              Красные окружности — найденные пробоины,
              зелёный крест — точка прицеливания, точка «STP» —
              средняя точка попадания, жёлтая окружность — R50.
              Изображение показано в системе координат эталона.
            </div>

            <div
              v-for="note in result.notes"
              :key="note"
              class="alert alert-warning py-2 mt-2 mb-0"
            >
              {{ note }}
            </div>
          </div>

          <div class="col-12 col-lg-4">
            <div class="card card-body">
              <h3 class="h6 mb-3">
                Показатели
              </h3>

              <table
                class="table table-sm align-middle mb-0"
              >
                <tbody>
                  <tr
                    v-for="row in metricRows"
                    :key="row.label"
                  >
                    <th
                      scope="row"
                      class="fw-normal"
                    >
                      {{ row.label }}
                    </th>

                    <td
                      class="text-end text-nowrap"
                    >
                      {{ row.value }}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>

            <a
              :href="pngUrl(result.overlay_base64)"
              download="result.png"
              class="btn btn-outline-dark w-100 mt-3"
            >
              Скачать результат
            </a>

            <a
              :href="pngUrl(result.mask_base64)"
              download="mask.png"
              class="btn btn-outline-secondary w-100 mt-2"
            >
              Скачать маску
            </a>
          </div>
        </div>

        <div
          v-if="result.shots.length"
          class="mt-4"
        >
          <h3 class="h6 mb-2">
            Пробоины
          </h3>

          <div class="table-responsive">
            <table
              class="table table-sm align-middle mb-1"
            >
              <thead>
                <tr>
                  <th scope="col">№</th>
                  <th scope="col" class="text-end">
                    X, мм
                  </th>
                  <th scope="col" class="text-end">
                    Y, мм
                  </th>
                  <th scope="col" class="text-end">
                    Уверенность
                  </th>
                </tr>
              </thead>

              <tbody>
                <tr
                  v-for="shot in result.shots"
                  :key="shot.number"
                >
                  <td>{{ shot.number }}</td>
                  <td class="text-end">
                    {{ shot.x_mm.toFixed(2) }}
                  </td>
                  <td class="text-end">
                    {{ shot.y_mm.toFixed(2) }}
                  </td>
                  <td class="text-end">
                    {{ Math.round(shot.confidence * 100) }} %
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          <div class="small text-body-secondary">
            Координаты — относительно точки прицеливания,
            ось X вправо, ось Y вниз.
          </div>
        </div>
      </template>
    </div>
  </section>
</template>

<style scoped>
.image-card {
  height: 100%;
  padding: 16px;
  border: 1px solid #dee2e6;
  border-radius: 8px;
}

.image-preview {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 280px;
  overflow: hidden;
  background-color: #f5f6f8;
  border: 1px solid #dee2e6;
  border-radius: 6px;
}

.image-preview img {
  width: 100%;
  height: 100%;
  object-fit: contain;
}

.result-container {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 300px;
  overflow: hidden;
  background-color: #f5f6f8;
  border: 1px solid #dee2e6;
  border-radius: 8px;
}

.result-image {
  display: block;
  max-width: 100%;
  max-height: 75vh;
  object-fit: contain;
}

summary {
  cursor: pointer;
}

@media (max-width: 768px) {
  .image-preview {
    height: 220px;
  }
}
</style>