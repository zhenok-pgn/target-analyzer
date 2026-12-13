import {
  api,
  signOut,
  token,
} from '../api'

export interface MediaAsset {
  id: string
  session_id: string

  asset_type: 'image' | 'frame'

  original_filename: string | null

  mime_type: string
  size_bytes: number

  sha256: string | null

  uploaded_at: string
  retention_until: string | null
  deleted_at: string | null
}

export interface MediaUploadResponse extends MediaAsset {
  width: number
  height: number
}

export interface ImageAnalysisRequest {
  reference_id: string
  current_id: string

  // Если не задано, масштаб определяется по рамке листа.
  mm_per_pixel?: number

  // Если не задано, берётся калибр сессии (или 9 мм).
  bullet_diameter_mm?: number

  min_hole_diameter_mm: number
  max_hole_diameter_mm: number
  min_intensity_drop: number
}

export interface DetectedShot {
  number: number

  // Миллиметры относительно точки прицеливания, ось Y вниз.
  x_mm: number
  y_mm: number

  radius_mm: number
  confidence: number
}

export interface ShotMetrics {
  shot_count: number

  mean_x_mm: number
  mean_y_mm: number

  std_x_mm: number
  std_y_mm: number

  mean_radius_mm: number
  extreme_spread_mm: number
  r50_mm: number

  displacement_mm: number
  azimuth_deg: number
}

export interface ImageAnalysisResult {
  reference_id: string
  current_id: string

  width: number
  height: number

  mm_per_pixel: number
  scale_source: 'sheet' | 'request'

  alignment_method: string
  alignment_inliers: number

  shots: DetectedShot[]
  metrics: ShotMetrics | null

  notes: string[]

  overlay_base64: string
  mask_base64: string
  aligned_base64: string
}

async function mediaRequest(
  path: string,
  options: RequestInit = {},
): Promise<Response> {
  const bearer = token.value

  const headers = new Headers(options.headers)

  if (bearer) {
    headers.set(
      'Authorization',
      `Bearer ${bearer}`,
    )
  }

  let response: Response

  try {
    response = await fetch(
      `/api/v1${path}`,
      {
        ...options,
        headers,
      },
    )
  } catch {
    throw new Error(
      'Нет связи с сервером.',
    )
  }

  if (response.ok) {
    return response
  }

  if (
    response.status === 401 &&
    bearer &&
    bearer === token.value
  ) {
    signOut()

    throw new Error(
      'Срок входа истёк. Войдите снова.',
    )
  }

  const payload = await response
    .json()
    .catch(() => null)

  if (typeof payload?.detail === 'string') {
    throw new Error(payload.detail)
  }

  throw new Error(
    `Ошибка сервера (${response.status}).`,
  )
}

export async function uploadImage(
  sessionId: string,
  file: File,
): Promise<MediaUploadResponse> {
  const params = new URLSearchParams({
    filename: file.name,
  })

  const response = await mediaRequest(
    `/sessions/${sessionId}/media/binary?${params}`,
    {
      method: 'POST',

      headers: {
        'Content-Type':
          file.type || 'application/octet-stream',
      },

      body: file,
    },
  )

  return await response.json() as MediaUploadResponse
}

export async function getSessionImages(
  sessionId: string,
): Promise<MediaAsset[]> {
  const assets = await api<MediaAsset[]>(
    `/sessions/${sessionId}/media`,
  )

  return assets.filter(
    asset => asset.asset_type === 'image',
  )
}

export async function getImageContent(
  sessionId: string,
  assetId: string,
): Promise<Blob> {
  const response = await mediaRequest(
    `/sessions/${sessionId}/media/${assetId}/content`,
  )

  return await response.blob()
}

export async function analyzeImages(
  sessionId: string,
  data: ImageAnalysisRequest,
): Promise<ImageAnalysisResult> {
  const response = await mediaRequest(
    `/sessions/${sessionId}/image-analysis`,
    {
      method: 'POST',

      headers: {
        'Content-Type': 'application/json',
      },

      body: JSON.stringify(data),
    },
  )

  return await response.json() as ImageAnalysisResult
}
