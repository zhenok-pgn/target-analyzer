import { ref } from 'vue'

export function useTask() {
  const busy = ref(false)
  const error = ref('')

  async function run(action: () => Promise<void>) {
    if (busy.value) return

    busy.value = true
    error.value = ''
    try {
      await action()
    } catch (cause) {
      error.value = cause instanceof Error ? cause.message : 'Ошибка запроса.'
    } finally {
      busy.value = false
    }
  }

  return { busy, error, run }
}