import { ref, shallowRef } from 'vue'

export interface User {
  id: string
  login: string
}

export interface Session {
  id: string
  name: string
  status: string
  source_type: string
  created_at: string
}

export interface Series {
  id: string
  number: number
  status: string
}

export interface Profile {
  id: string
  name: string
  versions: { id: string; version: number }[]
}

const storageKey = 'target-analyzer.access-token'

export const token = ref(sessionStorage.getItem(storageKey) ?? '')
export const currentUser = shallowRef<User | null>(null)

export function signOut() {
  sessionStorage.removeItem(storageKey)
  token.value = ''
  currentUser.value = null
}

interface RequestOptions {
  method?: 'GET' | 'POST'
  body?: unknown
  bearer?: string
}

const errorMessages: Record<string, string> = {
  invalid_credentials: 'Неверный логин или пароль.',
  user_already_exists: 'Этот логин уже занят.',
  profile_already_exists: 'Профиль с таким названием уже существует.',
}

export async function api<T>(
  path: string,
  { method = 'GET', body, bearer = token.value }: RequestOptions = {},
): Promise<T> {
  const headers = new Headers()
  if (bearer) headers.set('Authorization', `Bearer ${bearer}`)
  if (body !== undefined) headers.set('Content-Type', 'application/json')

  let response: Response
  try {
    response = await fetch(`/api/v1${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new Error('Нет связи с сервером. Проверьте подключение и повторите.')
  }

  if (response.ok) return await response.json() as T

  const payload = await response.json().catch(() => null)
  const detail = payload?.detail

  if (response.status === 401 && bearer && bearer === token.value) {
    signOut()
    throw new Error('Срок входа истёк. Войдите снова.')
  }

  if (detail?.code && errorMessages[detail.code]) {
    throw new Error(errorMessages[detail.code])
  }
  if (response.status === 422) {
    throw new Error('Проверьте значения полей формы.')
  }
  if (typeof detail === 'string') throw new Error(detail)
  throw new Error(`Ошибка сервера (${response.status}).`)
}

export async function signIn(login: string, password: string) {
  const result = await api<{ access_token: string }>('/auth/login', {
    method: 'POST',
    bearer: '',
    body: { login, password },
  })

  const user = await api<User>('/auth/me', { bearer: result.access_token })
  sessionStorage.setItem(storageKey, result.access_token)
  currentUser.value = user
  token.value = result.access_token
}

export async function restoreUser() {
  const saved = token.value
  if (!saved) return

  const user = await api<User>('/auth/me', { bearer: saved })
  if (token.value === saved) currentUser.value = user
}

const statusNames: Record<string, string> = {
  created: 'Создана',
  processing: 'В работе',
  active: 'Активна',
  completed: 'Завершена',
  cancelled: 'Отменена',
  archived: 'В архиве',
}

export function statusName(status: string) {
  return statusNames[status] ?? status
}