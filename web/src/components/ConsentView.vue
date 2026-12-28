<script setup lang="ts">
import { onMounted, ref } from 'vue'
import * as api from '../api'
import type { LegalDocsResponse } from '../api'

const emit = defineEmits<{ agreed: []; logout: []; openDoc: [type: string]; notify: [text: string] }>()

const docs = ref<LegalDocsResponse['docs']>([])
const contact = ref('')
const agreed = ref(false)
const busy = ref(false)
const shaking = ref(false)

onMounted(async () => {
  try {
    const d = await api.getLegalDocs()
    docs.value = d.docs
    contact.value = d.contact
  } catch (e) {
    emit('notify', (e as Error).message || '合规文档加载失败')
  }
})

async function agree() {
  if (!agreed.value) {
    shaking.value = true
    setTimeout(() => (shaking.value = false), 500)
    emit('notify', '请先勾选「我已阅读并同意上述文档」')
    return
  }
  busy.value = true
  try {
    await api.postLegalConsent(['terms', 'privacy', 'minor'])
    emit('agreed')
  } catch (e) {
    emit('notify', (e as Error).message || '提交失败，请重试')
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="consent">
    <div class="card">
      <span class="mark" aria-hidden="true"></span>
      <h1>欢迎使用小橘练习</h1>
      <p class="sub">为了提供练习与学习记录服务，请先阅读并同意以下文档</p>

      <div class="doc-list">
        <button v-for="d in docs" :key="d.type" type="button" class="doc" @click="emit('openDoc', d.type)">
          <span class="doc-ico" aria-hidden="true">
            <svg viewBox="0 0 24 24"><path d="M6 3.5h9l4 4V20a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V4.5a1 1 0 0 1 1-1z" /><path d="M9 9h6M9 12.5h6M9 16h4" /></svg>
          </span>
          <span class="doc-body">
            <b>{{ d.title }}</b>
            <small>版本 {{ d.version }} · {{ d.summary }}</small>
          </span>
          <span class="doc-link">查看 →</span>
        </button>
      </div>

      <label class="agree" :class="{ shake: shaking }">
        <input v-model="agreed" type="checkbox" />
        <span>我已阅读并同意 <b>《用户协议》</b>、<b>《隐私政策》</b> 和 <b>《未成年人保护与监护人须知》</b></span>
      </label>

      <button class="btn-primary" type="button" :disabled="busy" @click="agree">同意并继续</button>
      <button class="btn-secondary" type="button" :disabled="busy" @click="emit('logout')">暂不同意，退出登录</button>

      <p class="foot">
        我们不会收集你的手机号与微信昵称；<br />
        你可以随时在「我的 → 账号与数据」导出或注销账号。
      </p>
    </div>
  </div>
</template>

<style scoped>
.consent {
  min-height: 100dvh;
  display: flex;
  align-items: flex-start;
  justify-content: center;
  padding: 4vh 16px 24px;
  background: var(--page);
}
.card {
  width: 100%;
  max-width: 430px;
  background: var(--surface, #fff);
  border: 1px solid var(--line, #e4ece7);
  border-radius: 26px;
  padding: 30px 22px 22px;
  text-align: center;
  box-shadow: 0 24px 60px -36px rgba(18, 51, 44, 0.4);
}
.mark {
  display: inline-block;
  width: 62px;
  height: 62px;
  border-radius: 50%;
  background: radial-gradient(circle at 34% 30%, #ffc56b, #ff9a1f 72%);
  box-shadow: 0 10px 22px -10px rgba(238, 134, 20, 0.8);
}
h1 { font-size: 21px; font-weight: 800; margin-top: 12px; }
.sub { font-size: 13px; color: var(--muted, #667); margin: 6px 0 16px; }
.doc-list { display: flex; flex-direction: column; gap: 9px; text-align: left; }
.doc {
  display: flex;
  align-items: center;
  gap: 11px;
  width: 100%;
  padding: 12px;
  border: 1px solid var(--line, #e4ece7);
  border-radius: 14px;
  background: #fff;
  text-align: left;
}
.doc:hover { border-color: var(--green-300, #bcd8cd); }
.doc-ico { flex: none; width: 36px; height: 36px; border-radius: 10px; background: var(--green-50, #eef6f2); display: grid; place-items: center; }
.doc-ico svg { width: 18px; height: 18px; fill: none; stroke: var(--green-700, #167a52); stroke-width: 1.7; stroke-linecap: round; stroke-linejoin: round; }
.doc-body { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
.doc-body b { font-size: 14px; }
.doc-body small { font-size: 11.5px; color: var(--muted, #667); }
.doc-link { flex: none; font-size: 12.5px; font-weight: 700; color: var(--green-700, #167a52); }
.agree {
  display: flex;
  gap: 9px;
  align-items: flex-start;
  margin: 15px 2px 14px;
  font-size: 13px;
  line-height: 1.55;
  text-align: left;
  cursor: pointer;
}
.agree input { width: 18px; height: 18px; flex: none; accent-color: var(--green-700, #167a52); margin-top: 2px; }
.agree b { color: var(--green-800, #12503e); }
.agree.shake { animation: shake 0.4s; }
@keyframes shake { 0%, 100% { transform: translateX(0); } 25% { transform: translateX(-5px); } 75% { transform: translateX(5px); } }
@media (prefers-reduced-motion: reduce) { .agree.shake { animation: none; } }
.btn-primary {
  width: 100%;
  min-height: 48px;
  border-radius: 14px;
  background: var(--green-700, #167a52);
  color: #fff;
  font-size: 15.5px;
  font-weight: 700;
}
.btn-primary:disabled { opacity: 0.65; }
.btn-secondary {
  width: 100%;
  min-height: 46px;
  margin-top: 9px;
  border-radius: 14px;
  border: 1px solid var(--line, #e4ece7);
  background: #fff;
  font-size: 14.5px;
  font-weight: 600;
  color: var(--text, #223);
}
.foot { margin-top: 15px; font-size: 12px; line-height: 1.7; color: var(--muted, #667); }
</style>
