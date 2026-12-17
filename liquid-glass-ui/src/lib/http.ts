/**
 * A JSON client for one ARGUS backend.
 *
 * Mirrors the original UI's `api()` helper: JSON in, JSON out, and a non-2xx response throws an
 * Error carrying FastAPI's `detail` (or the status text). The base path is the Vite proxy prefix
 * (`/api` for the main backend, `/demo-api` for the demo backend), so the browser never needs CORS.
 */
export class ApiError extends Error {
  readonly status: number

  constructor(message: string, status: number) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

function detailOf(body: unknown, fallback: string): string {
  if (body && typeof body === 'object' && 'detail' in body) {
    const detail = (body as { detail: unknown }).detail
    if (typeof detail === 'string') return detail
    // FastAPI validation errors arrive as a list of {loc, msg}.
    if (Array.isArray(detail)) {
      return detail
        .map((d) => (d && typeof d === 'object' && 'msg' in d ? String((d as { msg: unknown }).msg) : String(d)))
        .join('; ')
    }
    if (detail != null) return String(detail)
  }
  return fallback
}

/** What to start when the proxy cannot reach a backend, keyed by proxy prefix. */
const START_HINT: Record<string, string> = {
  '/api': 'Start it from the repo root with `python run.py` (port 8000).',
  '/demo-api': 'Start it from the repo root with `python demo/run.py` (port 7860).',
}

export function createClient(base: string) {
  async function request<T>(path: string, init?: RequestInit): Promise<T> {
    let res: Response
    try {
      res = await fetch(base + path, {
        ...init,
        headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
      })
    } catch (err) {
      throw new ApiError(`Server unreachable (${(err as Error).message})`, 0)
    }
    const text = await res.text().catch(() => '')
    // Vite's proxy answers a refused connection with an empty 5xx: the backend is not running.
    if (!res.ok && res.status >= 500 && !text.trim()) {
      throw new ApiError(`The ARGUS backend is not running. ${START_HINT[base] ?? ''}`.trim(), res.status)
    }
    let body: unknown = {}
    try {
      body = text ? JSON.parse(text) : {}
    } catch {
      /* not JSON */
    }
    if (!res.ok) throw new ApiError(detailOf(body, res.statusText || `HTTP ${res.status}`), res.status)
    return body as T
  }

  return {
    base,
    get: <T,>(path: string) => request<T>(path),
    post: <T,>(path: string, payload?: unknown) =>
      request<T>(path, { method: 'POST', body: payload === undefined ? undefined : JSON.stringify(payload) }),
  }
}

export type Client = ReturnType<typeof createClient>
