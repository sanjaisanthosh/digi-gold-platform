export type AppEnv = 'local' | 'qa' | 'prod'

const stripTrailingSlash = (value: string): string => value.trim().replace(/\/+$/, '')

function resolveAppEnv(): AppEnv {
  const explicit = import.meta.env.VITE_APP_ENV?.trim().toLowerCase()
  if (explicit === 'local' || explicit === 'qa' || explicit === 'prod') {
    return explicit
  }

  const mode = import.meta.env.MODE?.trim().toLowerCase()
  if (mode === 'qa') return 'qa'
  if (mode === 'prod' || mode === 'production') return 'prod'
  return 'local'
}

function resolveApiOrigin(apiBaseUrl: string): string {
  if (/^https?:\/\//i.test(apiBaseUrl)) {
    try {
      return new URL(apiBaseUrl).origin
    } catch {
      return ''
    }
  }
  return ''
}

function resolveTenantSlug(): string {
  const fromEnv = import.meta.env.VITE_TENANT_SLUG?.trim()
  if (fromEnv) return fromEnv

  if (typeof window !== 'undefined') {
    const [first] = window.location.hostname.split('.')
    if (first && first !== 'localhost' && first !== '127') {
      return first
    }
  }

  return 'demo'
}

export const APP_ENV: AppEnv = resolveAppEnv()
export const IS_LOCAL = APP_ENV === 'local'
export const IS_QA = APP_ENV === 'qa'
export const IS_PROD = APP_ENV === 'prod'

export const API_BASE_URL = stripTrailingSlash(import.meta.env.VITE_API_BASE_URL || '/api/v1')
export const API_ORIGIN = resolveApiOrigin(API_BASE_URL)
export const TENANT_SLUG = resolveTenantSlug()

/**
 * Resolve relative API asset paths (such as `/media/...` logos or favicons) against
 * the configured API origin when `API_BASE_URL` points to a separate host.
 */
export function resolveAssetUrl(url?: string | null): string {
  const trimmed = url?.trim() ?? ''
  if (!trimmed) return ''
  if (/^(https?:)?\/\//i.test(trimmed) || /^(data|blob):/i.test(trimmed)) {
    return trimmed
  }
  if (!API_ORIGIN) return trimmed
  const path = trimmed.startsWith('/') ? trimmed : `/${trimmed}`
  return `${API_ORIGIN}${path}`
}
