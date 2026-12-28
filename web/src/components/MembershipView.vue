<script setup lang="ts">
import { computed, onActivated, onMounted, ref } from 'vue'
import * as api from '../api'
import type { MembershipMe, MembershipOrder, MembershipPlan, MembershipPlansResponse } from '../api'

const emit = defineEmits<{
  (e: 'back'): void
  (e: 'notify', text: string): void
}>()

const loading = ref(true)
const loadErr = ref('')
const plansData = ref<MembershipPlansResponse | null>(null)
const me = ref<MembershipMe | null>(null)
const orders = ref<MembershipOrder[]>([])
const busyPlanId = ref(0)
/** 下单成功后的确认弹窗（测试模式支付说明） */
const confirmOrder = ref<MembershipOrder | null>(null)
const payBusy = ref(false)
const cancelBusyId = ref(0)
let loadSeq = 0

const membershipEnabled = computed(() => !!plansData.value?.enabled)
const isWechat = computed(() => (plansData.value?.paymentMode ?? 'mock') === 'wechat')
const meActive = computed(() => !!me.value?.active)
const planCount = computed(() => plansData.value?.plans.length ?? 0)

const orderStatus: Record<MembershipOrder['status'], [string, string]> = {
  pending: ['待支付', 'pending'],
  paid: ['已支付', 'paid'],
  cancelled: ['已取消', 'cancelled'],
  refunded: ['已退款', 'refunded'],
}

function fmtMoney(cents: number): string {
  return '¥' + (cents / 100).toFixed(2)
}
function fmtMoneyTrim(cents: number): string {
  return '¥' + (cents / 100).toFixed(2).replace(/\.?0+$/, '')
}
function fmtDateTime(iso: string | null): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (isNaN(d.getTime())) return String(iso).replace('T', ' ').slice(0, 16)
  const p = (n: number) => (n < 10 ? '0' : '') + n
  return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()) + ' ' + p(d.getHours()) + ':' + p(d.getMinutes())
}
/** 年卡/季卡展示折合月价（按整月数换算，与效果图口径一致） */
function perMonth(plan: MembershipPlan): string | null {
  if (plan.durationDays < 90) return null
  const months = Math.round(plan.durationDays / 30)
  if (!months) return null
  return fmtMoneyTrim(Math.round(plan.priceCents / months)) + ' / 月'
}

async function loadAll() {
  const seq = ++loadSeq
  loading.value = !me.value
  loadErr.value = ''
  const results = await Promise.allSettled([
    api.getMembershipPlans(),
    api.getMembershipMe(),
    api.getMembershipOrders(),
  ])
  if (seq !== loadSeq) return
  const [p, m, o] = results
  if (p.status === 'fulfilled') plansData.value = p.value
  if (m.status === 'fulfilled') me.value = m.value
  if (o.status === 'fulfilled') orders.value = o.value
  const failed = results.find((r) => r.status === 'rejected')
  if (failed) {
    loadErr.value = (failed as PromiseRejectedResult).reason?.message || '加载失败，请稍后重试'
  }
  loading.value = false
}

onMounted(loadAll)
onActivated(loadAll)

async function openOrder(plan: MembershipPlan) {
  if (isWechat.value || busyPlanId.value) return
  busyPlanId.value = plan.id
  try {
    const r = await api.createMembershipOrder(plan.id)
    confirmOrder.value = r.order
    // 下单后立即刷新订单列表：用户在确认弹窗点「稍后再说」时，待支付订单已在列表中
    loadAll()
  } catch (e) {
    emit('notify', (e as Error).message || '下单失败，请重试')
  } finally {
    busyPlanId.value = 0
  }
}

async function payConfirm() {
  const order = confirmOrder.value
  if (!order || payBusy.value) return
  payBusy.value = true
  try {
    await api.mockPayOrder(order.id)
    confirmOrder.value = null
    emit('notify', '支付成功，会员已生效')
    await loadAll()
  } catch (e) {
    emit('notify', (e as Error).message || '支付失败，请重试')
  } finally {
    payBusy.value = false
  }
}

function closeConfirm() {
  if (payBusy.value) return
  confirmOrder.value = null
}

async function cancelOrder(order: MembershipOrder) {
  if (cancelBusyId.value) return
  cancelBusyId.value = order.id
  try {
    await api.cancelMembershipOrder(order.id)
    emit('notify', '订单已取消')
    await loadAll()
  } catch (e) {
    emit('notify', (e as Error).message || '取消失败，请重试')
  } finally {
    cancelBusyId.value = 0
  }
}
</script>

<template>
  <div class="membership">
    <header class="ms-head">
      <button class="back" type="button" aria-label="返回我的" @click="emit('back')">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m14.5 6-6 6 6 6" /></svg>
      </button>
      <h2>会员中心</h2>
      <span class="tag warm">测试版</span>
    </header>

    <div v-if="loading" class="state"><span class="spinner" aria-hidden="true"></span>正在加载会员信息…</div>

    <div v-else-if="loadErr" class="state">
      <div class="ico warm" aria-hidden="true">!</div>
      <h3>会员信息加载失败</h3>
      <p>{{ loadErr }}</p>
      <div class="actions"><button class="btn-secondary" type="button" @click="loadAll">重试</button></div>
    </div>

    <template v-else>
      <div v-if="!membershipEnabled" class="card off-card">
        <h3>会员功能暂未开放</h3>
        <p>管理员已关闭会员功能；已购会员权益不受影响，到期前仍正常生效。</p>
      </div>

      <template v-else>
        <!-- 会员状态卡 -->
        <section class="ms-card" :class="{ active: meActive }">
          <div class="ms-card-top">
            <span>小橘练习会员</span>
            <span class="ms-state">{{ meActive ? '生效中' : '未开通' }}</span>
          </div>
          <template v-if="meActive && me">
            <div class="ms-plan">{{ me.planName }}会员</div>
            <div class="ms-valid">有效期至 <b>{{ fmtDateTime(me.expiresAt).slice(0, 10) }}</b> · 剩余 <b>{{ me.daysLeft }}</b> 天</div>
            <div class="ms-card-foot">
              <span>续费从当前到期时间顺延，不覆盖剩余天数</span>
            </div>
          </template>
          <template v-else>
            <div class="ms-plan empty">开通会员</div>
            <div class="ms-valid">解锁全部学科题库与学习数据分析</div>
            <div class="ms-card-foot"><span>测试版价格为演示价，正式商用前需核价</span></div>
          </template>
        </section>

        <!-- 套餐列表 -->
        <div class="sec-head">
          <h3>选择套餐</h3>
          <span>测试版价格为演示价</span>
        </div>
        <div v-if="!planCount" class="card off-card"><p>暂无可用套餐</p></div>
        <section
          v-for="plan in plansData?.plans || []"
          :key="plan.id"
          class="card plan-card"
        >
          <div class="plan-main">
            <div class="plan-name">
              <b>{{ plan.name }}</b>
              <span class="tag warm">{{ plan.durationDays }} 天</span>
              <span v-if="plan.code === 'quarter'" class="tag hot">推荐</span>
            </div>
            <div class="plan-desc">
              {{ plan.description }}
              <template v-if="perMonth(plan)">（折合 {{ perMonth(plan) }}）</template>
            </div>
            <div class="plan-features">
              <span v-for="f in plan.features" :key="f" class="chip">{{ f }}</span>
            </div>
          </div>
          <div class="plan-side">
            <div class="plan-price">
              <b>{{ fmtMoneyTrim(plan.priceCents) }}</b>
              <s v-if="plan.originalPriceCents > 0">{{ fmtMoneyTrim(plan.originalPriceCents) }}</s>
            </div>
            <button
              class="btn-primary plan-buy"
              type="button"
              :disabled="isWechat || busyPlanId === plan.id"
              @click="openOrder(plan)"
            >
              {{ busyPlanId === plan.id ? '下单中…' : (meActive ? '立即续费' : '立即开通') }}
            </button>
            <small v-if="isWechat" class="plan-blocked">微信支付待接入</small>
          </div>
        </section>

        <div class="mock-note" role="note">
          <b>测试模式支付：</b>不会真实扣款；微信支付待接入。
        </div>

        <!-- 我的订单 -->
        <div class="sec-head">
          <h3>我的订单</h3>
          <span>最近 50 条</span>
        </div>
        <div v-if="!orders.length" class="card off-card"><p>还没有订单</p></div>
        <section v-for="o in orders" :key="o.id" class="card order-card">
          <div class="order-main">
            <div class="order-title"><b>{{ o.planName }} · {{ o.durationDays }} 天</b>
              <span class="tag" :class="'st-' + o.status">{{ orderStatus[o.status][0] }}</span>
            </div>
            <div class="order-no">{{ o.orderNo }}</div>
          </div>
          <div class="order-side">
            <div class="order-meta">{{ fmtMoney(o.amountCents) }} · {{ fmtDateTime(o.createdAt) }}</div>
            <button
              v-if="o.status === 'pending'"
              class="btn-ghost sm"
              type="button"
              :disabled="cancelBusyId === o.id"
              @click="cancelOrder(o)"
            >
              {{ cancelBusyId === o.id ? '取消中…' : '取消订单' }}
            </button>
          </div>
        </section>
      </template>
    </template>

    <!-- 确认支付弹窗：明确标注测试模式不真实扣款 -->
    <div v-if="confirmOrder" class="modal-mask" @click.self="closeConfirm">
      <div class="confirm-card" role="dialog" aria-modal="true" aria-labelledby="payConfirmTitle">
        <h3 id="payConfirmTitle">确认支付</h3>
        <div class="confirm-plan">
          <b>{{ confirmOrder.planName }} · {{ confirmOrder.durationDays }} 天</b>
          <span class="confirm-price">{{ fmtMoney(confirmOrder.amountCents) }}</span>
        </div>
        <p class="confirm-note">
          订单号：{{ confirmOrder.orderNo }}<br />
          <b>测试模式支付 · 不会真实扣款</b><br />
          支付成功后会员立即生效；会员未到期时从当前到期时间顺延。
        </p>
        <div class="confirm-actions">
          <button class="btn-ghost" type="button" :disabled="payBusy" @click="closeConfirm">稍后再说</button>
          <button class="btn-primary" type="button" :disabled="payBusy" @click="payConfirm">
            {{ payBusy ? '支付中…' : '测试支付' }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.membership { display: block; padding: 2px 2px 12px; }
.ms-head { display: flex; align-items: center; gap: 10px; padding: 4px 0 12px; }
.ms-head h2 { flex: 1; font-size: 20px; font-weight: 800; }
.back {
  width: 38px;
  height: 38px;
  border-radius: 12px;
  background: #fff;
  border: 1px solid var(--line-strong);
  display: grid;
  place-items: center;
  transition: background 0.15s;
}
.back:hover { background: #f5f9f7; }
.back svg { width: 20px; height: 20px; fill: none; stroke: var(--ink); stroke-width: 2.2; stroke-linecap: round; stroke-linejoin: round; }
.tag { display: inline-flex; align-items: center; height: 22px; padding: 0 8px; border-radius: 999px; font-size: 11.5px; font-weight: 700; }
.tag.warm { background: var(--orange-100); color: #a65f07; }
.tag.hot { background: var(--green-600); color: #fff; }
.tag.st-pending { background: var(--orange-100); color: #a65f07; }
.tag.st-paid { background: var(--green-50); color: var(--green-700); }
.tag.st-cancelled { background: #eef2f0; color: #7b8f89; }
.tag.st-refunded { background: var(--red-50); color: #a33a22; }

.state { padding: 40px 12px; text-align: center; color: var(--muted); display: flex; flex-direction: column; align-items: center; gap: 10px; }
.state h3 { font-size: 17px; font-weight: 800; color: var(--ink); }
.state .actions { margin-top: 4px; }
.spinner { width: 20px; height: 20px; border-radius: 50%; border: 2.5px solid #cfe0d9; border-top-color: var(--green-600); display: inline-block; animation: spin 0.8s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
.ico { width: 44px; height: 44px; border-radius: 14px; display: grid; place-items: center; font-size: 20px; font-weight: 800; }
.ico.warm { background: var(--orange-100); color: #a65f07; }

.card { background: #fff; border: 1px solid var(--card-line); border-radius: 16px; box-shadow: 0 10px 24px -22px rgba(18, 51, 44, 0.35); }
.off-card { padding: 16px; margin-bottom: 10px; }
.off-card h3 { font-size: 15.5px; font-weight: 800; }
.off-card p { margin-top: 5px; font-size: 13px; line-height: 1.65; color: var(--muted); }

.ms-card {
  position: relative;
  overflow: hidden;
  border-radius: 18px;
  padding: 18px;
  color: #fff;
  background: linear-gradient(135deg, #0d5b4c, #0a463a 60%, #083a31);
  box-shadow: 0 18px 36px -24px rgba(8, 58, 49, 0.9);
  margin-bottom: 16px;
}
.ms-card-top { display: flex; align-items: center; justify-content: space-between; font-size: 13px; color: rgba(255, 255, 255, 0.78); }
.ms-state { font-weight: 800; }
.ms-plan { margin-top: 8px; font-size: 26px; font-weight: 800; letter-spacing: 0.5px; }
.ms-plan.empty { color: rgba(255, 255, 255, 0.9); }
.ms-valid { margin-top: 6px; font-size: 13.5px; color: rgba(255, 255, 255, 0.82); }
.ms-valid b { color: #ffd08a; font-weight: 800; }
.ms-card-foot { margin-top: 14px; padding-top: 11px; border-top: 1px solid rgba(255, 255, 255, 0.16); font-size: 12px; color: rgba(255, 255, 255, 0.62); }

.sec-head { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; margin: 2px 2px 9px; }
.sec-head h3 { font-size: 17px; font-weight: 800; }
.sec-head span { font-size: 12px; color: var(--muted); }

.plan-card { display: flex; gap: 12px; padding: 15px 16px; margin-bottom: 10px; }
.plan-main { flex: 1; min-width: 0; }
.plan-name { display: flex; align-items: center; flex-wrap: wrap; gap: 7px; }
.plan-name b { font-size: 17px; font-weight: 800; }
.plan-desc { margin-top: 4px; font-size: 12.5px; color: var(--muted); line-height: 1.6; }
.plan-features { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 9px; }
.chip { display: inline-block; height: 22px; line-height: 22px; padding: 0 8px; border-radius: 999px; font-size: 11.5px; font-weight: 700; background: var(--green-50); color: var(--green-700); }
.plan-side { flex: none; display: flex; flex-direction: column; align-items: flex-end; gap: 8px; }
.plan-price { text-align: right; }
.plan-price b { display: block; font-size: 24px; font-weight: 800; line-height: 1.15; }
.plan-price s { font-size: 12px; color: #9aada7; }
.plan-buy { min-width: 96px; }
.plan-blocked { font-size: 11px; color: #a65f07; }

.btn-primary {
  min-height: 42px;
  padding: 0 16px;
  border-radius: 13px;
  background: var(--green-600);
  color: #fff;
  font-size: 14.5px;
  font-weight: 700;
  transition: background 0.15s, transform 0.1s;
}
.btn-primary:hover { background: var(--green-700); }
.btn-primary:active { transform: scale(0.97); }
.btn-primary:disabled { opacity: 0.5; cursor: not-allowed; }
.btn-ghost {
  min-height: 42px;
  padding: 0 14px;
  border-radius: 13px;
  background: #fff;
  border: 1px solid var(--line-strong);
  color: var(--ink-2);
  font-size: 14px;
  font-weight: 700;
}
.btn-ghost.sm { min-height: 32px; padding: 0 11px; font-size: 12.5px; border-radius: 10px; }
.btn-ghost:disabled { opacity: 0.55; cursor: not-allowed; }

.mock-note {
  margin: 2px 0 16px;
  background: var(--orange-100);
  color: #7c4a03;
  border-radius: 12px;
  padding: 10px 13px;
  font-size: 12.5px;
  line-height: 1.65;
}
.mock-note b { color: #a65f07; }

.order-card { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 13px 15px; margin-bottom: 10px; }
.order-title { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; font-size: 14.5px; }
.order-no { margin-top: 3px; font-size: 12px; color: var(--muted); font-variant-numeric: tabular-nums; }
.order-side { display: flex; flex-direction: column; align-items: flex-end; gap: 7px; }
.order-meta { font-size: 12.5px; color: var(--ink-2); font-variant-numeric: tabular-nums; }

.modal-mask {
  position: fixed;
  inset: 0;
  z-index: 60;
  background: rgba(18, 51, 44, 0.5);
  display: grid;
  place-items: center;
  padding: 20px;
}
.confirm-card { width: 100%; max-width: 360px; background: #fff; border-radius: 18px; padding: 20px; box-shadow: 0 30px 70px -30px rgba(18, 51, 44, 0.55); }
.confirm-card h3 { font-size: 17px; font-weight: 800; }
.confirm-plan { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-top: 13px; padding: 12px 13px; background: #f6faf8; border-radius: 12px; }
.confirm-plan b { font-size: 14.5px; }
.confirm-price { font-size: 20px; font-weight: 800; color: var(--green-700); }
.confirm-note { margin-top: 11px; font-size: 12.5px; line-height: 1.8; color: var(--muted); }
.confirm-note b { color: #a65f07; }
.confirm-actions { display: flex; gap: 9px; margin-top: 14px; }
.confirm-actions .btn-ghost { flex: 1; }
.confirm-actions .btn-primary { flex: 1.4; }
</style>
