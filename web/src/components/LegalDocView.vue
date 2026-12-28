<script setup lang="ts">
import { onMounted, ref } from 'vue'
import * as api from '../api'
import type { LegalDocDetail } from '../api'

const props = defineProps<{ docType: string }>()
const emit = defineEmits<{ back: []; notify: [text: string] }>()

const doc = ref<LegalDocDetail | null>(null)
const error = ref('')

onMounted(async () => {
  try {
    doc.value = await api.getLegalDoc(props.docType)
  } catch (e) {
    error.value = (e as Error).message || '文档加载失败'
  }
})
</script>

<template>
  <div class="legal">
    <div class="head">
      <button class="back" type="button" @click="emit('back')">← 返回</button>
      <span v-if="doc" class="ver">v{{ doc.version }}</span>
    </div>
    <div v-if="error" class="state">
      <div class="ico warm" aria-hidden="true">!</div>
      <h3>文档加载失败</h3>
      <p>{{ error }}</p>
      <div class="actions"><button class="btn-secondary" type="button" @click="emit('back')">返回</button></div>
    </div>
    <template v-else-if="doc">
      <h1>{{ doc.title }}</h1>
      <p class="meta">生效日期 {{ doc.updatedAt }} · 适用产品：小橘练习（H5 与微信小程序）</p>
      <section class="card">
        <div v-for="sec in doc.sections" :key="sec.heading" class="sec">
          <h2>{{ sec.heading }}</h2>
          <p>{{ sec.body }}</p>
        </div>
      </section>
      <button class="btn-primary" type="button" @click="emit('back')">我已知晓</button>
    </template>
    <div v-else class="loading"><span class="spinner" aria-hidden="true"></span>正在加载文档…</div>
  </div>
</template>

<style scoped>
.legal { padding: 10px 16px 30px; }
.head { display: flex; align-items: center; justify-content: space-between; min-height: 44px; }
.back { min-height: 44px; padding: 0 10px 0 4px; border-radius: 10px; font-size: 14.5px; font-weight: 700; color: var(--green-800, #12503e); }
.back:hover { background: var(--green-50, #eef6f2); }
.ver { font-size: 12px; font-weight: 700; color: #9a5a08; background: var(--orange-100, #fdf0dc); padding: 4px 10px; border-radius: 999px; }
h1 { font-size: 20px; font-weight: 800; margin-top: 6px; }
.meta { font-size: 12.5px; color: var(--muted, #667); margin: 6px 0 12px; }
.card { background: #fff; border: 1px solid var(--line, #e4ece7); border-radius: 18px; padding: 18px 16px; }
.sec + .sec { margin-top: 16px; padding-top: 14px; border-top: 1px dashed var(--line, #e4ece7); }
.sec h2 { font-size: 14.5px; font-weight: 800; }
.sec p { font-size: 13.5px; line-height: 1.75; color: var(--text, #223); margin-top: 5px; white-space: pre-line; }
.btn-primary {
  width: 100%;
  min-height: 48px;
  margin-top: 14px;
  border-radius: 14px;
  background: var(--green-700, #167a52);
  color: #fff;
  font-size: 15.5px;
  font-weight: 700;
}
.state { text-align: center; padding: 40px 0; }
.state h3 { font-size: 16px; font-weight: 800; margin-top: 8px; }
.state p { font-size: 13px; color: var(--muted, #667); margin: 6px 0 12px; }
.ico { display: inline-grid; place-items: center; width: 40px; height: 40px; border-radius: 50%; font-weight: 800; }
.ico.warm { background: var(--orange-100, #fdf0dc); color: #9a5a08; }
.btn-secondary { min-height: 42px; padding: 0 16px; border-radius: 12px; border: 1px solid var(--line, #e4ece7); background: #fff; font-weight: 700; }
.loading { display: flex; align-items: center; justify-content: center; gap: 9px; padding: 48px 0; color: var(--muted, #667); font-size: 14px; }
.spinner {
  width: 18px;
  height: 18px;
  border-radius: 50%;
  border: 2px solid var(--line, #e4ece7);
  border-top-color: var(--green-700, #167a52);
  animation: spin 0.8s linear infinite;
}
@keyframes spin { to { transform: rotate(360deg); } }
</style>
