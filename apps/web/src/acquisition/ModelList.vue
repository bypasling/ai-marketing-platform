<script setup lang="ts">
import { client, useListing, type Models } from './data'
const props = defineProps<{ workspace: string }>()
defineEmits<{ switches: [] }>()
const { data, busy, error, reload } = useListing<Models>(() => '/models', client(props.workspace).get)
</script>
<template>
  <section class="paper">
    <div class="acq-block acq-line">
      <h2>可用模型</h2>
      <button @click="$emit('switches')">管理模型开关</button>
    </div>
    <div v-if="error" role="alert" class="error">
      {{ error }}
      <button @click="reload()">重试</button>
    </div>
    <div v-else-if="busy" class="empty">正在读取模型…</div>
    <template v-else-if="data">
      <div class="acq-block">
        <div class="acq-line">
          <h3>内置离线分类器</h3>
          <b :class="data.builtin.enabled ? 'acq-positive' : 'muted'">
            {{ data.builtin.enabled ? '已启用' : '未启用' }}
          </b>
        </div>
        <p>{{ data.builtin.model }}</p>
        <p class="muted">
          本机分析短句，辅助识别买方、卖方和教程。小样本训练结果仅供复核，评分明细以原文和产品依据为准。
        </p>
      </div>
      <div class="acq-block">
        <h3>单条线索复核</h3>
        <p class="muted">
          可在服务端通过 AMP_MODEL_ENDPOINTS
          配置本机模型或云端服务。请在密钥管理环境中保管凭据，浏览器只显示别名和模型信息。
        </p>
        <p v-if="!data.endpoints.length">尚未配置额外模型。无需密钥即可使用内置分析。</p>
        <div v-for="e in data.endpoints" :key="e.id" class="acq-line acq-compare">
          <span>{{ e.id }} · {{ e.provider }} · {{ e.model }}</span>
          <span>{{ e.external ? '云端' : '本机' }} · {{ e.enabled ? '已启用' : '未启用' }}</span>
        </div>
        <p>提交入口位于线索详情。每次云端调用都需要单独确认，重载页面不会再次提交。</p>
      </div>
    </template>
  </section>
</template>
