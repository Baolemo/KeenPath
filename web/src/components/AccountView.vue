<script setup lang="ts">
import { onMounted, ref } from 'vue'
import * as api from '../api'
import type { MeAccount } from '../api'

const emit = defineEmits<{ back: []; openDoc: [type: string]; notify: [text: string]; deleted: [] }>()

const account = ref<MeAccount | null>(null)
const error = ref('')
const busy = ref(false)
const showDeleteModal = ref(false)
const confirmText = ref('')
const reason = ref('')

onMounted(load)

async function load() {
  try {
    account.value = await api.getMeAccount()
    error.value = ''
  } catch (e) {
    error.value = (e as Error).message || '加载失败'
  }
}

async function doExport() {
  busy.value = true
  try {
    await api.downloadMyExport()
    emit('notify', '导出成功，已开始下载 JSON 文件')
  } catch (e) {
    emit('notify', (e as Error).message || '导出失败')
  } finally {
    busy.value = false
  }
}

function openDeleteModal() {
  confirmText.value = ''
  reason.value = ''
  showDeleteModal.value = true
}

async function submitDeletion() {
  if (confirmText.value.trim() !== '注销账号') {
    emit('notify', '请在输入框中填写「注销账号」以确认')
    return
  }
  busy.value = true
  try {
    await api.requestDeletion(confirmText.value.trim(), reason.value.trim())
    showDeleteModal.value = false
    emit('notify', '注销申请已提交，7 天冷静期内可撤销')
    emit('deleted')
    await load()
  } catch (e) {
    emit('notify', (e as Error).message || '提交失败')
  } finally {
    busy.value = false
  }
}

async function doCancel() {
  busy.value = true
  try {
    await api.cancelDeletion()
    emit('notify', '已撤销注销申请')
    emit('deleted')
    await load()
  } catch (e) {
    emit('notify', (e as Error).message || '撤销失败')
  } finally {
    busy.value = false
  }
}

function fmtDate(iso: string | null): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (isNaN(d.getTime())) return iso
  const p = (n: number) => (n < 10 ? '0' : '') + n
  return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate())
}

function fmtTime(iso: string | null): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (isNaN(d.getTime())) return iso
  const p = (n: number) => (n < 10 ? '0' : '') + n
  return fmtDate(iso) + ' ' + p(d.getHours()) + ':' + p(d.getMinutes())
}

const DOC_NAME: Record<string, string> = { terms: '用户协议', privacy: '隐私政策', minor: '未成年人保护须知' }
</script>

<template>
  <div class="account">
    <div class="head">
      <button class="back" type="button" @click="emit('back')">← 返回</button>
      <h1>账号与数据</h1>
    </div>

    <div v-if="error" class="state">
      <div class="ico warm" aria-hidden="true">!</div>
      <h3>加载失败</h3>
      <p>{{ error }}</p>
      <div class="actions"><button class="btn-secondary" type="button" @click="load">重试</button></div>
    </div>

    <template v-else-if="account">
      <section class="card">
        <h2>数据导出</h2>
        <p class="desc">导出你的账号资料、学习记录、订单与同意记录（JSON，不含密码与微信标识）。</p>
        <button class="btn-outline" type="button" :disabled="busy" @click="doExport">导出我的数据（JSON）</button>
      </section>

      <section class="card">
        <h2>注销账号</h2>
        <p class="desc">提交后 7 天内可撤销；到期或管理员执行后，学习数据与同意记录将被删除，账号匿名化，订单与支付记录按法规保留。</p>
        <div v-if="account.deletion && account.deletion.status === 'pending'" class="pending-bar">
          <span>注销申请已提交 · 将于 {{ fmtDate(account.deletion.scheduledAt) }} 执行，到期前可撤销</span>
        </div>
        <div v-else-if="account.deletion && account.deletion.status === 'completed'" class="pending-bar done">
          <span>账号已于 {{ fmtTime(account.deletion.completedAt) }} 注销</span>
        </div>
        <div v-else-if="account.deletion && account.deletion.status === 'cancelled'" class="pending-bar muted">
          <span>最近一次注销申请已于 {{ fmtTime(account.deletion.cancelledAt) }} 撤销</span>
        </div>
        <button
          v-if="account.deletion && account.deletion.status === 'pending'"
          class="btn-danger-outline"
          type="button"
          :disabled="busy"
          @click="doCancel"
        >
          撤销注销申请
        </button>
        <button v-else class="btn-danger" type="button" :disabled="busy" @click="openDeleteModal">申请注销账号</button>
      </section>

      <section class="card">
        <h2>同意记录</h2>
        <div v-if="!account.consents.length" class="empty">暂无同意记录</div>
        <div v-for="c in account.consents" :key="c.docType + c.version" class="consent-row">
          <div class="consent-doc">
            <b>{{ DOC_NAME[c.docType] || c.docType }}</b>
            <small>v{{ c.version }}</small>
          </div>
          <span class="ok-text">已同意 · {{ fmtTime(c.agreedAt) }}</span>
        </div>
      </section>

      <section class="card">
        <h2>合规文档</h2>
        <button v-for="d in account.docs" :key="d.type" type="button" class="doc-row" @click="emit('openDoc', d.type)">
          <span>{{ DOC_NAME[d.type] || d.type }}</span>
          <span class="doc-link">查看 →</span>
        </button>
      </section>
    </template>

    <div v-else class="loading"><span class="spinner" aria-hidden="true"></span>正在加载…</div>

    <div v-if="showDeleteModal" class="modal" role="dialog" aria-modal="true" @click.self="showDeleteModal = false">
      <div class="modal-card">
        <h3>申请注销账号</h3>
        <p class="modal-desc">
          注销后 7 天内可撤销；到期或管理员执行后，学习数据与同意记录将被删除、账号匿名化，订单与支付记录按法规保留（去标识）。<br />
          请输入 <b>注销账号</b> 以确认：
        </p>
        <input v-model="confirmText" type="text" placeholder="输入：注销账号" aria-label="确认注销" />
        <input v-model="reason" type="text" maxlength="200" placeholder="注销原因（可选，≤200 字）" aria-label="注销原因" />
        <div class="modal-actions">
          <button class="btn-secondary" type="button" @click="showDeleteModal = false">再想想</button>
          <button class="btn-danger" type="button" :disabled="busy" @click="submitDeletion">确认申请注销</button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.account { padding: 10px 16px 30px; }
.head { display: flex; align-items: center; gap: 6px; min-height: 44px; margin-bottom: 6px; }
.back { min-height: 44px; padding: 0 10px 0 4px; border-radius: 10px; font-size: 14.5px; font-weight: 700; color: var(--green-800, #12503e); }
.back:hover { background: var(--green-50, #eef6f2); }
.head h1 { font-size: 19px; font-weight: 800; }
.card { background: #fff; border: 1px solid var(--line, #e4ece7); border-radius: 18px; padding: 16px; margin-bottom: 12px; }
.card h2 { font-size: 15.5px; font-weight: 800; }
.desc { font-size: 13px; line-height: 1.7; color: var(--muted, #667); margin: 6px 0 12px; }
.btn-outline {
  width: 100%;
  min-height: 46px;
  border-radius: 13px;
  border: 1.5px solid var(--green-300, #bcd8cd);
  background: #fff;
  color: var(--green-800, #12503e);
  font-size: 14.5px;
  font-weight: 700;
}
.btn-outline:disabled, .btn-danger:disabled, .btn-danger-outline:disabled { opacity: 0.6; }
.btn-danger {
  width: 100%;
  min-height: 46px;
  border-radius: 13px;
  background: #c0392b;
  color: #fff;
  font-size: 14.5px;
  font-weight: 700;
}
.btn-danger-outline {
  width: 100%;
  min-height: 46px;
  border-radius: 13px;
  border: 1.5px solid #e5b4ad;
  background: #fff;
  color: #c0392b;
  font-size: 14.5px;
  font-weight: 700;
}
.pending-bar {
  background: var(--orange-100, #fdf0dc);
  color: #8a5408;
  font-size: 13px;
  line-height: 1.6;
  border-radius: 12px;
  padding: 10px 12px;
  margin-bottom: 10px;
}
.pending-bar.done { background: var(--green-50, #eef6f2); color: var(--green-800, #12503e); }
.pending-bar.muted { background: #f1f4f2; color: var(--muted, #667); }
.consent-row { padding: 9px 0; border-top: 1px dashed var(--line, #e4ece7); }
.consent-row:first-of-type { border-top: none; }
.consent-doc { display: flex; align-items: baseline; gap: 7px; flex-wrap: wrap; }
.consent-doc b { font-size: 13.5px; }
.consent-doc small { font-size: 11.5px; color: var(--muted, #667); }
.ok-text { display: block; margin-top: 2px; font-size: 12.5px; font-weight: 700; color: var(--green-700, #167a52); }
.doc-row { display: flex; align-items: center; justify-content: space-between; width: 100%; padding: 11px 0; font-size: 14px; border-top: 1px dashed var(--line, #e4ece7); }
.doc-row:first-of-type { border-top: none; }
.doc-link { font-size: 12.5px; font-weight: 700; color: var(--green-700, #167a52); }
.empty { font-size: 13px; color: var(--muted, #667); padding: 8px 0; }
.state { text-align: center; padding: 40px 0; }
.state h3 { font-size: 16px; font-weight: 800; margin-top: 8px; }
.state p { font-size: 13px; color: var(--muted, #667); margin: 6px 0 12px; }
.ico { display: inline-grid; place-items: center; width: 40px; height: 40px; border-radius: 50%; font-weight: 800; }
.ico.warm { background: var(--orange-100, #fdf0dc); color: #9a5a08; }
.btn-secondary { min-height: 42px; padding: 0 16px; border-radius: 12px; border: 1px solid var(--line, #e4ece7); background: #fff; font-weight: 700; }
.loading { display: flex; align-items: center; justify-content: center; gap: 9px; padding: 48px 0; color: var(--muted, #667); font-size: 14px; }
.spinner {
  width: 18px; height: 18px; border-radius: 50%;
  border: 2px solid var(--line, #e4ece7);
  border-top-color: var(--green-700, #167a52);
  animation: spin 0.8s linear infinite;
}
@keyframes spin { to { transform: rotate(360deg); } }
.modal {
  position: fixed; inset: 0; z-index: 60;
  background: rgba(18, 51, 44, 0.45);
  display: flex; align-items: center; justify-content: center;
  padding: 20px;
}
.modal-card { width: 100%; max-width: 400px; background: #fff; border-radius: 18px; padding: 18px; }
.modal-card h3 { font-size: 16.5px; font-weight: 800; }
.modal-desc { font-size: 13px; line-height: 1.7; color: var(--muted, #667); margin: 8px 0 12px; }
.modal-card input {
  width: 100%;
  min-height: 44px;
  border: 1px solid var(--line, #e4ece7);
  border-radius: 12px;
  padding: 0 12px;
  font-size: 14px;
  margin-bottom: 9px;
}
.modal-actions { display: grid; grid-template-columns: 1fr 1fr; gap: 9px; margin-top: 4px; }
</style>
