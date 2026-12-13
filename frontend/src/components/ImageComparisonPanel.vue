<script setup lang="ts">
import {
  computed,
  onBeforeUnmount,
  onMounted,
  ref,
} from 'vue'

import {
  compareImages,
  getImageContent,
  getSessionImages,
  uploadImage,
  type ComparisonResult,
  type MediaAsset,
} from '../api/media'

const props = defineProps<{
  sessionId: string
}>()

type Role = 'reference' | 'current'

type ViewMode =
  | 'result'
  | 'mask'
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
  reference: 'Эталонное изображение',
  current: 'Итоговое изображение',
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
    label: 'Маска',
  },
  {
    id: 'reference',
    label: 'Эталон',
  },
  {
    id: 'current',
    label: 'Итоговое изображение',
  },
]

const images = ref<Record<Role, ImageSlot>>({
  reference: emptySlot(),
  current: emptySlot(),
})

const assets = ref<MediaAsset[]>([])

const threshold = ref(30)
const minArea = ref(20)

const busy = ref(false)
const error = ref('')
const operation = ref('')

const result = ref<ComparisonResult | null>(null)

const viewMode = ref<ViewMode>('result')

let disposed = false

const canAnalyze = computed(() => {
  const reference = images.value.reference
  const current = images.value.current

  return (
    !busy.value &&
    !!(reference.file || reference.id) &&
    !!(current.file || current.id) &&
    Number.isInteger(threshold.value) &&
    threshold.value >= 1 &&
    threshold.value <= 255 &&
    Number.isInteger(minArea.value) &&
    minArea.value >= 1 &&
    minArea.value <= 100000
  )
})

const displayedImage = computed(() => {
  if (viewMode.value === 'reference') {
    return images.value.reference.url
  }

  if (viewMode.value === 'current') {
    return images.value.current.url
  }

  if (!result.value) return ''

  if (viewMode.value === 'mask') {
    return (
      'data:image/png;base64,' +
      result.value.mask_base64
    )
  }

  return (
    'data:image/png;base64,' +
    result.value.visualization_base64
  )
})

const metricRows = computed(() => {
  const data = result.value

  if (!data) return []

  return [
    {
      label: 'Областей изменений',
      value: String(data.region_count),
    },
    {
      label: 'Изменённых пикселей',
      value: data.changed_pixels.toLocaleString('ru-RU'),
    },
    {
      label: 'Доля изменений',
      value: `${data.changed_percent} %`,
    },
    {
      label: 'MAE',
      value: data.mae.toFixed(4),
    },
    {
      label: 'RMSE',
      value: data.rmse.toFixed(4),
    },
    {
      label: 'Разрешение',
      value: `${data.width} × ${data.height}`,
    },
  ]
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

    operation.value = 'Сравнение изображений…'

    const response = await compareImages(
      props.sessionId,
      {
        reference_id: referenceId,
        current_id: currentId,
        threshold: threshold.value,
        min_area: minArea.value,
      },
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
        Метод обработки — вычитание фона.
      </p>

      <p class="small text-body-secondary">
        Выберите два пространственно совмещённых
        изображения одинакового разрешения.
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
                Порог различия — {{ threshold }}
              </label>

              <input
                v-model.number="threshold"
                class="form-range"
                type="range"
                min="1"
                max="255"
                @input="clearResult"
              />
            </div>

            <div class="col-12 col-md-6">
              <label class="form-label">
                Минимальная площадь, пикс.
              </label>

              <input
                v-model.number="minArea"
                class="form-control"
                type="number"
                min="1"
                max="100000"
                @input="clearResult"
              />
            </div>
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
                alt="Результат сравнения"
              />
            </div>

            <div
              v-if="viewMode === 'result'"
              class="small text-body-secondary mt-2"
            >
              Оранжевым цветом выделены
              изменившиеся области изображения.
            </div>
          </div>

          <div class="col-12 col-lg-4">
            <div class="card card-body">
              <h3 class="h6 mb-3">
                Показатели сравнения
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
              :href="
                'data:image/png;base64,' +
                result.visualization_base64
              "
              download="comparison.png"
              class="btn btn-outline-dark w-100 mt-3"
            >
              Скачать результат
            </a>

            <a
              :href="
                'data:image/png;base64,' +
                result.mask_base64
              "
              download="mask.png"
              class="btn btn-outline-secondary w-100 mt-2"
            >
              Скачать маску
            </a>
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