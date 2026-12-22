import { computed, onMounted, ref, watch } from 'vue'
import { api, ApiError, explain, type Config, type Workspace, type Pause, type FlagValue } from './api'

export type Selection = { kind: string; id?: string; parents: Record<string, string>; expires?: string }
export type Mode = 'scope' | 'pause' | 'pauses' | 'release' | 'preview' | ''
export const initial: Selection = { kind: 'workspace', parents: {} }

export function useConfig(ws: Workspace, dirty: (value: boolean) => void) {
  const current = ref<Config>(),
    trial = ref<Config>(),
    busy = ref(false)
  const mode = ref<Mode>(''),
    scope = ref<Selection>(initial)
  const changes = ref<Record<string, FlagValue>>({})
  const changeReason = ref(''),
    pauseReason = ref(''),
    alert = ref(''),
    notice = ref(''),
    dialogError = ref('')
  const reason = computed({
    get: () => (mode.value === 'preview' ? changeReason.value : pauseReason.value),
    set(value: string) {
      if (mode.value === 'preview') changeReason.value = value
      else pauseReason.value = value
    },
  })
  const conflict = ref(false),
    pauseKey = ref('*'),
    toRelease = ref<Pause>()
  const count = computed(() => Object.keys(changes.value).length)
  const workspace = ws.id
  watch(count, (n) => dirty(n > 0), { flush: 'sync' })
  const canWrite = ws.permissions.includes('features.write')
  const canPause = ws.permissions.includes('features.pause')
  const canPauseHere = computed(() => canPause && ['workspace', 'account'].includes(scope.value.kind))
  const newValue = (key: string) =>
    key in changes.value ? changes.value[key] : current.value?.flags[key].value
  function edit(key: string, value: FlagValue) {
    if (!canWrite || busy.value || !current.value) return
    if (current.value.flags[key].value === value) delete changes.value[key]
    else changes.value[key] = value
    changeReason.value = ''
    notice.value = ''
  }
  function reset() {
    changes.value = {}
    changeReason.value = ''
    conflict.value = false
    alert.value = ''
    notice.value = ''
    trial.value = undefined
  }
  function open(next: Mode) {
    mode.value = next
    dialogError.value = ''
    pauseReason.value = ''
  }
  function close() {
    if (!busy.value) open('')
  }
  function failure(err: unknown) {
    if (err instanceof ApiError && err.status === 412) {
      open('')
      conflict.value = true
      alert.value = count.value
        ? '配置已更新，草稿已保留。请重新核对后再提交。'
        : '配置已更新，请重新核对后再操作。'
    } else if (mode.value) dialogError.value = explain(err)
    else alert.value = explain(err)
  }
  async function read(selection: Selection) {
    const params = new URLSearchParams(selection.parents)
    if (selection.id) params.set(selection.kind, selection.id)
    return api<Config>('/features?' + params.toString(), { workspace })
  }
  async function load(selection: Selection = scope.value) {
    if (busy.value) return
    busy.value = true
    alert.value = ''
    dialogError.value = ''
    try {
      const fetched = await read(selection)
      current.value = fetched
      scope.value = selection
      reset()
      mode.value = ''
    } catch (err) {
      failure(err)
    } finally {
      busy.value = false
    }
  }
  onMounted(() => load())
  function payload() {
    const { kind, id, parents, expires } = scope.value
    return {
      scope: { kind, id },
      context: parents,
      changes: changes.value,
      reason: changeReason.value.trim() || '预览配置',
      ...(expires ? { expires_at: expires + ':00+08:00' } : {}),
    }
  }
  async function preview(rebase = false) {
    if (!current.value || busy.value) return
    busy.value = true
    alert.value = ''
    dialogError.value = ''
    notice.value = ''
    try {
      if (rebase) {
        current.value = await read(scope.value)
        conflict.value = false
        for (const [key, value] of Object.entries(changes.value)) {
          if (current.value.flags[key].value === value) delete changes.value[key]
        }
        if (!count.value) {
          changeReason.value = ''
          notice.value = '已读取最新配置。'
          return
        }
      }
      const test = await api<Config>('/features/preview', {
        method: 'POST',
        workspace,
        body: payload(),
      })
      if (test.version !== current.value.version)
        throw new ApiError(412, 'VERSION_CONFLICT', '配置已更新')
      trial.value = test
      open('preview')
    } catch (err) {
      failure(err)
    } finally {
      busy.value = false
    }
  }
  function pause(key: string) {
    pauseKey.value = key
    open('pause')
  }
  function release(entry: Pause) {
    toRelease.value = entry
    open('release')
  }
  async function commit() {
    if (!current.value || busy.value || !reason.value.trim()) return
    busy.value = true
    dialogError.value = ''
    notice.value = ''
    const version = current.value.version
    try {
      if (mode.value === 'preview') {
        const saved = await api<Config>('/features', {
          workspace,
          version,
          method: 'PATCH',
          body: payload(),
        })
        current.value = saved
        reset()
        notice.value = '已保存 v' + saved.version + '，可在变更记录中查看。'
      } else {
        const pausing = mode.value === 'pause'
        const path = pausing
          ? '/features/pauses'
          : '/features/pauses/' + toRelease.value!.id + '/release'
        const { kind, id } = scope.value
        const body = pausing
          ? { key: pauseKey.value, scope: { kind, id }, reason: reason.value }
          : { reason: reason.value }
        await api(path, { workspace, version, method: 'POST', body })
        open('')
        try {
          current.value = await read(scope.value)
        } catch {
          conflict.value = true
          alert.value = '暂停状态已更新，请重新核对当前配置。'
          return
        }
        notice.value = pausing ? '已暂停。原开关设置保留。' : '暂停已解除，按当前开关重新判断。'
      }
      open('')
      conflict.value = false
      alert.value = ''
    } catch (err) {
      failure(err)
    } finally {
      busy.value = false
    }
  }
  return {
    current,
    trial,
    busy,
    mode,
    scope,
    changes,
    reason,
    alert,
    notice,
    dialogError,
    conflict,
    pauseKey,
    toRelease,
    count,
    canWrite,
    canPause,
    canPauseHere,
    newValue,
    edit,
    reset,
    open,
    close,
    load,
    preview,
    pause,
    release,
    commit,
  }
}
