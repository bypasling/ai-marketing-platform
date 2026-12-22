export type Person = { id: string; username: string; personal_only: boolean }
export type Workspace = { id: string; name: string; role: string; permissions: string[] }
export type Member = { id: string; username: string; role: string }
export type FlagValue = boolean | null
export type Flag = {
  value: FlagValue
  expires_at: string | null
  enabled: boolean
  state: 'enabled' | 'disabled' | 'inherited' | 'waiting' | 'paused'
  source_scope: string | null
  missing_dependencies: string[]
}
export type Pause = {
  id: string
  scope: string
  key: string
  reason: string
  created_at: string
  actor: string
}
export type Config = {
  workspace_id: string
  scope: string
  version: number
  flags: Record<string, Flag>
  pauses: Pause[]
  affected?: string[]
}
export type Changes = {
  scope?: string
  key?: string
  from_version?: number
  items?: Record<string, { from: { value: boolean } | null; to: { value: boolean } | null }>
}
export type Audit = {
  id: number
  action: string
  username: string
  created_at: string
  detail: {
    version?: number
    reason?: string
    name?: string
    from?: string
    to?: string
    changes?: Changes
  }
}

export const roles: Record<string, string> = {
  owner: '所有者',
  admin: '管理员',
  operator: '运营',
  viewer: '只读成员',
}
export const levels: Record<string, string> = {
  instance: '实例',
  workspace: '工作区',
  brand: '品牌',
  channel: '渠道',
  account: '账号',
  campaign: '活动',
  run: '单次运行',
}
export const date = (value: string) =>
  new Intl.DateTimeFormat('zh-CN', {
    timeZone: 'Asia/Shanghai',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hourCycle: 'h23',
  }).format(new Date(value))

export function labelScope(key: string) {
  const [kind, ...rest] = key.split(':')
  const title = levels[kind] ?? kind
  return rest.length ? title + ' ' + rest.join(':') : title
}

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
  ) {
    super(message)
  }
}

export function explain(error: unknown): string {
  return error instanceof ApiError ? error.message : '未能连接本机服务，请检查服务状态后重试。'
}

type Options = { method?: string; body?: unknown; workspace?: string; version?: number; key?: string }
export async function api<T>(path: string, options: Options = {}): Promise<T> {
  const headers: Record<string, string> = { 'X-Requested-With': 'MarketingConsole' }
  if (options.body !== undefined) headers['Content-Type'] = 'application/json'
  if (options.workspace) headers['X-Workspace-ID'] = options.workspace
  if (options.version !== undefined) headers['If-Match'] = '"' + options.version + '"'
  if (options.key) headers['Idempotency-Key'] = options.key
  const res = await fetch('/api/v1' + path, {
    method: options.method ?? 'GET',
    headers,
    credentials: 'same-origin',
    cache: 'no-store',
    body: options.body === undefined ? undefined : JSON.stringify(options.body),
    signal: AbortSignal.timeout(20000),
  })
  if (res.status === 204) return undefined as T
  const data = await res.json()
  if (!res.ok) {
    if (data.code === 'AUTH_REQUIRED') window.dispatchEvent(new Event('session-expired'))
    throw new ApiError(res.status, data.code, data.message || '请求失败，请稍后重试。')
  }
  return data as T
}
