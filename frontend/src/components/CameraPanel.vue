<script setup lang="ts">
import { ref } from 'vue'

import VideoPanel from './VideoPanel.vue'
import ImageComparisonPanel from './ImageComparisonPanel.vue'

defineProps<{
  sessionId: string
}>()

type SourceMode = 'video' | 'image'

const mode = ref<SourceMode>('video')
</script>

<template>
  <div>
    <div class="card card-body mb-3">
      <h2 class="h5 mb-3">
        Режим работы
      </h2>

      <div
        class="btn-group align-self-start"
        role="group"
        aria-label="Режим работы"
      >
        <button
          type="button"
          class="btn"
          :class="
            mode === 'video'
              ? 'btn-dark'
              : 'btn-outline-dark'
          "
          @click="mode = 'video'"
        >
          Камера и видеозапись
        </button>

        <button
          type="button"
          class="btn"
          :class="
            mode === 'image'
              ? 'btn-dark'
              : 'btn-outline-dark'
          "
          @click="mode = 'image'"
        >
          Изображение
        </button>
      </div>
    </div>

    <VideoPanel
      v-if="mode === 'video'"
      :session-id="sessionId"
    />

    <ImageComparisonPanel
      v-else
      :session-id="sessionId"
    />
  </div>
</template>