import catalog from '../../../contracts/feature-catalog.json'
import type { Flag, FlagValue } from './api'

export const groups = catalog.groups
export const flags = groups.flatMap((g) => g.flags.map((f) => ({ ...f, group: g.id })))
export const names = Object.fromEntries(flags.map((f) => [f.key, f.label]))
export const label = (value: FlagValue) => (value === null ? '继承' : value ? '开启' : '关闭')
export const state = (f: Flag) =>
  ({
    enabled: '已开启',
    disabled: '已关闭',
    inherited: '未开启',
    waiting: '待依赖',
    paused: '已暂停',
  })[f.state]
