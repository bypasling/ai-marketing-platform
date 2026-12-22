import { api, date, explain } from '../api'
import { onBeforeUnmount, ref, shallowRef, watch } from 'vue'

export type Capabilities = {
  enabled: Record<string, boolean>
  preset: string[]
  version: number
  sources: { name: string; channel: string; account: string | null; product_id: string }[]
}
export type Fact = { text: string; source: string; expires_on: string | null }
export type Profile = {
  name: string
  description: string
  terms: string[]
  facts: Fact[]
  roles: string[]
  industries: string[]
  regions: string[]
  excluded: string[]
  minimum: number | null
  maximum: number | null
  size_required: boolean
  size_unit: string
  weights: number[]
  thresholds: number[]
}
export type ProductVersion = { version: number; profile: Profile; created_at: string }
export type Product = ProductVersion & { id: string }
export type Signal = {
  channel: string
  account?: string | null
  external_id?: string
  revision?: number
  text: string
  customer?: string | null
  author?: string | null
  url?: string | null
  published_at?: string | null
  expires_at?: string | null
  withdrawn?: boolean
  industry?: string | null
  role?: string | null
  size?: number | null
  region?: string | null
}
export type Batch = {
  product_id: string
  product_version: number
  channel?: string
} & (
  | { kind: 'form'; rows: Signal[] }
  | { kind: 'file'; filename: string; content: string; mapping: Record<string, string> }
)
export const rowStates = {
  created: '新增',
  updated: '更新',
  duplicate: '重复',
  stale: '旧修订',
  conflict: '冲突',
  error: '错误',
}
export type Counts = Partial<Record<keyof typeof rowStates, number>>
export type Receipt = {
  id?: string
  counts: Counts
  rows: {
    row: number
    state: keyof typeof rowStates
    reason: string
    lead_id?: string
    channel?: string
    external_id?: string
    excerpt?: string
    grade?: string | null
    score?: number | null
    status?: Status
  }[]
}
export const statuses = {
  valid: '有效',
  pending: '待复核',
  missing: '待补充',
  excluded: '已排除',
  expired: '已失效',
}
export type Status = keyof typeof statuses
export const stages = {
  initial: '初步接洽',
  demo: '演示',
  quoted: '已报价',
  negotiation: '洽谈中',
  won: '赢单',
  lost: '丢单',
}
export const intents: Record<string, string> = {
  quote: '询价',
  demo: '试用演示',
  sample: '打样',
  compare: '选型比较',
  none: '意向待确认',
}
export const identities: Record<string, string> = {
  buyer: '买方',
  seller: '供给方',
  negative: '无需求',
  tutorial: '内容分享',
  unknown: '身份待核实',
}
export type Customer = { id: string; name: string; profile: string; deals: number }
export type Deal = {
  id: string
  version: number
  stage: keyof typeof stages
  amount: string | null
  next_at: string | null
  customer: string
  customer_id: string
}
export type Opportunity = Deal & {
  lead_id: string
  status: Status
  product: string
  channel: string
  username: string
  excerpt: string
  score: number | null
  updated_at: string
}
export type Pipeline = { items: Opportunity[]; more: boolean }
export type Lead = {
  id: string
  product_id: string
  product: string
  product_version: number
  version: number
  latest_product: number
  channel: string
  external_id: string
  revision: number
  latest_revision: number
  outdated: boolean
  status: Status
  grade: string | null
  score: number | null
  reviewed: boolean
  created_at: string
  updated_at: string
  author: string | null
  customer: string | null
  published_at: string | null
  excerpt: string
  reason: string
  role: string
  intent: string
  deal_id: string | null
  stage: keyof typeof stages | null
}
export type Extraction = { role: string; intent: string; quote: string; fact_ids: string[] }
export type Assessment = Extraction & {
  dimensions: { title: string; points: number; max: number; evidence: string }[]
  terms: string[]
  size: number | null
  score: number | null
  grade: string | null
  status: Status
  reason: string
  rule: string
  evaluated_at: string
  unknown: string[]
  suggestion: ({ model: string; reason?: string } & Partial<Extraction>) | null
}
export type Job = {
  id: string
  state: string
  lead_version: number
  model: string
  output: Extraction | null
  reason: string | null
  created_at: string
}
export type Detail = Lead & {
  signal: Signal
  result: Assessment
  assessments: {
    version: number
    product_version: number
    revision: number
    product: Profile
    result: Assessment
    feature_version: number
  }[]
  revisions: { revision: number; body: Signal; created_at: string; batch_id: string }[]
  events: {
    id: number
    kind: string
    details: {
      note: string
      status?: Status
      stage?: keyof typeof stages
      amount?: string | null
      next_at?: string | null
    }
    username: string
    created_at: string
  }[]
  jobs: Job[]
  deal?: Deal & { profile: string }
}
export type Models = {
  builtin: { model: string; enabled: boolean }
  endpoints: { id: string; provider: string; model: string; external: boolean; enabled: boolean }[]
}
export const channels = ['小红书', '抖音', '快手', 'AI 问答', '知乎', '网站表单', '手动录入']
export const grades = ['S', 'A', 'B', 'C', 'D']
export const nameOf = (lead: Lead) => lead.customer || lead.author || lead.channel + '需求'
export const points = (n?: number | null) => (n == null ? '未评分' : n + ' 分')
export function money(amount: string | null | undefined) {
  if (amount == null) return '未填写'
  const [yuan, fen = ''] = amount.split('.')
  return '¥' + yuan.replace(/\B(?=(\d{3})+(?!\d))/g, ',') + '.' + fen.padEnd(2, '0')
}
export function beijingInput(iso: string) {
  // SV sorts year/month/day; local form values always represent Beijing wall time.
  return new Intl.DateTimeFormat('sv-SE', {
    timeZone: 'Asia/Shanghai',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  })
    .format(new Date(iso))
    .replace(' ', 'T')
}
export const today = () => beijingInput(new Date().toISOString()).slice(0, 10)
export const when = (value: string | null) => (value ? date(value).slice(0, -3) : '未安排时间')
export function query(values: Record<string, string>) {
  return new URLSearchParams(Object.entries(values).filter(([, v]) => v.trim())).toString()
}

// Keep the same idempotency key across timeouts for exactly one unchanged command.
export function client(workspace: string) {
  let last = '',
    key = ''
  return {
    get: <T>(url: string) => api<T>(url, { workspace }),
    preview: <T>(url: string, body: unknown) => api<T>(url, { method: 'POST', workspace, body }),
    async post<T>(url: string, body: unknown): Promise<T> {
      const signature = JSON.stringify([url, body])
      if (last !== signature) {
        last = signature
        key = crypto.randomUUID()
      }
      const response = await api<T>(url, { method: 'POST', workspace, body, key })
      last = ''
      return response
    },
  }
}

// An old request may finish after a newer query. Only the newest result owns the view.
export function useListing<T>(source: () => string, fetchPage: (url: string) => Promise<T>) {
  const data = shallowRef<T>(),
    busy = ref(false),
    error = ref('')
  let generation = 0
  async function reload(url = source(), combine?: (before: T, next: T) => T) {
    const ticket = ++generation
    busy.value = true
    error.value = ''
    try {
      const response = await fetchPage(url)
      if (generation === ticket)
        data.value = combine && data.value ? combine(data.value, response) : response
    } catch (e) {
      if (generation === ticket) error.value = explain(e)
    } finally {
      if (generation === ticket) busy.value = false
    }
  }
  watch(
    source,
    (url) => {
      data.value = undefined
      void reload(url)
    },
    { immediate: true },
  )
  onBeforeUnmount(() => {
    generation++
  })
  return { data, busy, error, reload }
}

export function compactSignal(value: Signal): Signal {
  return Object.fromEntries(Object.entries(value).filter(([, v]) => v !== '' && v != null)) as Signal
}
