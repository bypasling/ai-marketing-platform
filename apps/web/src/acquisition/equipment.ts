import { today, type Profile, type Signal } from './data'

export function newProfile(): Profile {
  return {
    name: '',
    description: '',
    terms: [],
    industries: [],
    roles: [],
    regions: [],
    excluded: [],
    minimum: null,
    maximum: null,
    size_unit: '',
    size_required: false,
    facts: [],
    weights: [30, 25, 15, 10, 10, 10],
    thresholds: [90, 75, 60, 40],
  }
}
export function equipment(): Profile {
  return {
    ...newProfile(),
    name: '自动贴标机',
    description: '面向瓶装产品生产线，按采购台数匹配设备需求。',
    terms: ['自动贴标机', '贴标机', '圆瓶贴标', '自动贴标'],
    industries: ['食品', '饮料', '日化'],
    roles: ['采购', '负责人', '厂长'],
    excluded: ['二手'],
    minimum: 2,
    maximum: 50,
    size_unit: '台',
    size_required: true,
    facts: [{ text: '自动贴标机支持圆瓶贴标', source: '设备手册 2.1', expires_on: null }],
  }
}

// These records enter a workspace only after the operator chooses and confirms them.
export function sampleRows(): Signal[] {
  const day = today()
  return [
    ['小红书', '云岸食品', '食品厂采购，准备新上 6 台自动贴标机，要求支持圆瓶贴标，请报价。'],
    ['抖音', '星野饮料', '饮料厂采购 3 台自动贴标机，想先看样，可否安排演示？'],
    ['快手', '南堤日化', '日化厂需要 8 台自动贴标机，求推荐适合洗手液圆瓶的机型。'],
    ['AI 问答', '望原包装', '想为新线采购 4 台贴标机，预算多少？'],
    ['网站表单', '北海澜食品', '我们有 120 人，食品厂要增加 2 台圆瓶贴标设备，哪家好？'],
    ['知乎', '清帆饮料', '饮料小厂采购自动贴标机，想了解报价，台数还没定。'],
    ['小红书', '画溪制造', '我们是厂家，自动贴标机厂家直销，欢迎询价。'],
    ['抖音', '杉谷食品', '食品厂采购 1 台自动贴标机，能报价吗？'],
    ['快手', '风岚工坊', '自动贴标机保养教程，教你换标带。'],
    ['AI 问答', '谷山包装', '需要二手自动贴标机 5 台，请报价。'],
  ].map(([channel, customer, text], i) => ({
    channel,
    customer,
    text,
    published_at: day,
    external_id: 'demo-equipment-' + day + '-' + (i + 1),
  }))
}
