<script setup lang="ts">
import { computed, onActivated, onMounted, ref, watch } from 'vue'
import * as api from '../api'
import type { DeletionRequestInfo, FeedbackItem, MembershipMe, User } from '../api'

const props = defineProps<{ user: User }>()
const emit = defineEmits<{
  (e: 'updated', user: User): void
  (e: 'logout'): void
  (e: 'notify', text: string): void
  (e: 'open-membership'): void
  (e: 'open-account'): void
  (e: 'open-report'): void
  (e: 'open-doc', type: string): void
}>()

const username = ref('')
const usernameBusy = ref(false)
const usernameErr = ref('')
/** 微信头像加载失败（如外链被网络拦截）时回退为用户名首字 */
const avatarBroken = ref(false)

const initial = computed(() => (props.user.username || '?').slice(0, 1))
const isAdmin = computed(() => props.user.role === 'admin')
const showAvatar = computed(() => !!props.user.avatarUrl && !avatarBroken.value)

// ---- 会员状态卡（只读展示；详情与购买在「会员中心」子视图）
const membership = ref<MembershipMe | null>(null)
const memberChecked = ref(false)

// ---- 注销申请状态（pending 时顶部提示条）
const deletionPending = ref<DeletionRequestInfo | null>(null)

async function loadDeletion() {
  try {
    const acc = await api.getMeAccount()
    deletionPending.value = acc.deletion && acc.deletion.status === 'pending' ? acc.deletion : null
  } catch {
    deletionPending.value = null
  }
}

async function loadMembership() {
  try {
    membership.value = await api.getMembershipMe()
  } catch {
    /* 会员状态加载失败不打断「我的」页，按未开通展示 */
    membership.value = null
  } finally {
    memberChecked.value = true
  }
}

// ---- 意见反馈
const fbType = ref<'question_error' | 'suggestion' | 'other'>('question_error')
const fbQuestionId = ref('')
const fbContent = ref('')
const fbBusy = ref(false)
const fbErr = ref('')
const fbList = ref<FeedbackItem[]>([])
const FB_TYPES: { key: 'question_error' | 'suggestion' | 'other'; label: string }[] = [
  { key: 'question_error', label: '题目纠错' },
  { key: 'suggestion', label: '功能建议' },
  { key: 'other', label: '其他' },
]
const FB_STATUS: Record<FeedbackItem['status'], [string, string]> = {
  open: ['待处理', 'st-pending'],
  resolved: ['已处理', 'st-paid'],
  rejected: ['已驳回', 'st-cancelled'],
}

async function loadFeedback() {
  try {
    fbList.value = await api.getMyFeedback()
  } catch {
    /* 我的反馈加载失败不打断页面 */
  }
}

async function submitFeedback() {
  fbErr.value = ''
  const content = fbContent.value.trim()
  if (content.length < 5) {
    fbErr.value = '反馈内容至少 5 个字'
    return
  }
  if (content.length > 500) {
    fbErr.value = '反馈内容不能超过 500 字'
    return
  }
  fbBusy.value = true
  try {
    const questionId = fbQuestionId.value.trim()
    await api.submitFeedback({
      type: fbType.value,
      questionId: questionId || undefined,
      content,
    })
    fbContent.value = ''
    fbQuestionId.value = ''
    emit('notify', '反馈已提交，感谢！处理结果会显示在下方')
    await loadFeedback()
  } catch (e) {
    fbErr.value = (e as Error).message || '提交失败，请重试'
  } finally {
    fbBusy.value = false
  }
}

function fmtDateTime(iso: string | null): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (isNaN(d.getTime())) return String(iso).replace('T', ' ').slice(0, 16)
  const p = (n: number) => (n < 10 ? '0' : '') + n
  return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()) + ' ' + p(d.getHours()) + ':' + p(d.getMinutes())
}

onMounted(() => {
  loadDeletion()
  loadMembership()
  loadFeedback()
})
onActivated(() => {
  loadDeletion()
  loadMembership()
  loadFeedback()
})

watch(
  () => props.user.avatarUrl,
  () => {
    avatarBroken.value = false
  },
)

async function saveUsername() {
  usernameErr.value = ''
  const name = username.value.trim()
  if (name === props.user.username) {
    usernameErr.value = '新用户名与当前用户名相同'
    return
  }
  usernameBusy.value = true
  try {
    const r = await api.updateUsername(name)
    emit('updated', r.user)
    username.value = ''
    emit('notify', '用户名已修改为「' + r.user.username + '」')
  } catch (e) {
    usernameErr.value = (e as Error).message || '修改失败，请重试'
  } finally {
    usernameBusy.value = false
  }
}
</script>

<template>
  <div class="profile">
    <div class="page-head">
      <h2>我的</h2>
      <p>账号信息保存在服务器数据库中，换设备用同一个微信登录，练习记录仍在。</p>
    </div>

    <section class="card me-card">
      <div class="avatar" aria-hidden="true">
        <img v-if="showAvatar" :src="user.avatarUrl || ''" alt="" referrerpolicy="no-referrer" @error="avatarBroken = true" />
        <template v-else>{{ initial }}</template>
      </div>
      <div class="me-info">
        <div class="me-name">
          <span class="name-text">{{ user.username }}</span>
          <span class="tag gray">{{ isAdmin ? '管理员' : '微信用户' }}</span>
        </div>
        <div class="me-sub">已通过微信登录</div>
        <div class="me-sub">注册于 {{ (user.createdAt || '').slice(0, 10) }}</div>
      </div>
    </section>

    <button v-if="deletionPending" type="button" class="card delete-banner" @click="emit('open-account')">
      账号注销申请处理中，将于 {{ (deletionPending.scheduledAt || '').slice(0, 10) }} 执行 · 点击查看
    </button>

    <section v-if="memberChecked" class="card member-card">
      <div class="member-ico" aria-hidden="true">👑</div>
      <div class="member-info">
        <b>{{ membership?.active ? (membership.planName || '会员') + '会员 · 生效中' : '未开通会员' }}</b>
        <small v-if="membership?.active">有效期至 {{ fmtDateTime(membership.expiresAt).slice(0, 10) }} · 剩余 {{ membership.daysLeft }} 天</small>
        <small v-else>开通会员，解锁全部学科题库与学习分析</small>
      </div>
      <button class="btn-member" type="button" @click="emit('open-membership')">会员中心 →</button>
    </section>

    <section class="card">
      <h3>账号与数据</h3>
      <p class="tip">导出你的学习数据，或申请注销账号；也可查看合规文档。</p>
      <div class="acc-rows">
        <button type="button" class="acc-row" @click="emit('open-report')">
          <span>成绩单（按册正确率与最近练习）</span><span class="acc-link">查看 →</span>
        </button>
        <button type="button" class="acc-row" @click="emit('open-account')">
          <span>数据导出与注销账号</span><span class="acc-link">账号与数据 →</span>
        </button>
        <button type="button" class="acc-row" @click="emit('open-doc', 'terms')">
          <span>用户协议 / 隐私政策</span><span class="acc-link">查看 →</span>
        </button>
      </div>
    </section>

    <section class="card form-card">
      <h3>意见反馈</h3>
      <p class="tip">遇到题目解析有误或想提建议，可以在这里告诉我们；处理结果会显示在下方。</p>
      <div class="fb-types" role="radiogroup" aria-label="反馈类型">
        <button
          v-for="t in FB_TYPES"
          :key="t.key"
          type="button"
          class="fb-type"
          :class="{ on: fbType === t.key }"
          :aria-pressed="fbType === t.key"
          @click="fbType = t.key"
        >
          {{ t.label }}
        </button>
      </div>
      <form novalidate @submit.prevent="submitFeedback">
        <input v-model="fbQuestionId" class="inp" type="text" maxlength="64" autocomplete="off" placeholder="关联题号（可选）：如 J7-m06-01" aria-label="关联题号" />
        <textarea v-model="fbContent" class="inp fb-text" maxlength="500" placeholder="请描述问题或建议（5–500 字）…" aria-label="反馈内容"></textarea>
        <div v-if="fbErr" class="err" role="alert">{{ fbErr }}</div>
        <button class="btn-secondary" type="submit" :disabled="fbBusy || !fbContent.trim()">{{ fbBusy ? '提交中…' : '提交反馈' }}</button>
      </form>
      <div v-if="fbList.length" class="fb-list">
        <div v-for="f in fbList" :key="f.id" class="fb-item">
          <div class="fb-item-head">
            <span class="tag blue">{{ f.type === 'question_error' ? '题目纠错' : (f.type === 'suggestion' ? '功能建议' : '其他') }}</span>
            <span class="tag" :class="FB_STATUS[f.status][1]">{{ FB_STATUS[f.status][0] }}</span>
            <span class="fb-time">{{ fmtDateTime(f.createdAt) }}</span>
          </div>
          <div class="fb-content">{{ f.content }}</div>
          <div v-if="f.status !== 'open' && f.resolutionNote" class="fb-note">处理备注：{{ f.resolutionNote }}</div>
        </div>
      </div>
    </section>

    <section class="card form-card">
      <h3>修改用户名</h3>
      <p class="tip">用户名是你在小橘练习里展示的名字：2–16 位中文、字母、数字或下划线，不能是纯数字，且不能与他人重复。当前用户名：<b>{{ user.username }}</b></p>
      <form novalidate @submit.prevent="saveUsername">
        <input v-model="username" class="inp" type="text" maxlength="16" autocomplete="off" placeholder="输入新用户名" aria-label="新用户名" @input="usernameErr = ''" />
        <div v-if="usernameErr" class="err" role="alert">{{ usernameErr }}</div>
        <button class="btn-secondary" type="submit" :disabled="usernameBusy || !username.trim()">{{ usernameBusy ? '保存中…' : '保存用户名' }}</button>
      </form>
    </section>

    <button class="btn-logout" type="button" @click="emit('logout')">退出登录</button>
    <p class="foot-note">测试版提醒：当前由微信登录，不收集、不展示手机号。未配置微信开放平台参数时使用「测试模式·模拟微信身份」登录，仅用于本地演示。</p>
  </div>
</template>

<style scoped>
.profile { display: block; }
.page-head { margin: 2px 2px 14px; }
.page-head h2 { font-size: 22px; font-weight: 800; letter-spacing: 0.2px; }
.page-head p { margin-top: 4px; font-size: 13.5px; line-height: 1.65; color: var(--muted); }

.me-card { display: flex; align-items: center; gap: 14px; padding: 16px; }
/* 缺陷 ② 修复：统一「我的」页卡片垂直间距，会员卡与下一张卡片不再 0 间距粘连 */
.profile > .card { margin-top: 12px; }
.profile > .me-card { margin-top: 0; }
.avatar {
  flex: none;
  width: 54px;
  height: 54px;
  border-radius: 50%;
  display: grid;
  place-items: center;
  overflow: hidden;
  font-size: 22px;
  font-weight: 800;
  color: #fff;
  background: linear-gradient(135deg, #ffb04a, #ee8614);
  box-shadow: 0 8px 16px -10px rgba(238, 134, 20, 0.9);
}
.avatar img { width: 100%; height: 100%; object-fit: cover; display: block; }
.me-info { min-width: 0; display: flex; flex-direction: column; gap: 2px; }
.me-name { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; }
.name-text { font-size: 18px; font-weight: 800; overflow-wrap: anywhere; }
.me-sub { font-size: 13px; color: var(--muted); }

.tag { display: inline-flex; align-items: center; height: 22px; padding: 0 8px; border-radius: 999px; font-size: 11.5px; font-weight: 700; }
.tag.gray { background: #eef2f0; color: #7b8f89; }
.tag.blue { background: #eef4ff; color: #3a6ed6; }
.tag.st-pending { background: #fff1da; color: #a65f07; }
.tag.st-paid { background: #e6f5ef; color: #00795f; }
.tag.st-cancelled { background: #eef2f0; color: #7b8f89; }

.member-card { display: flex; align-items: center; gap: 12px; padding: 14px 16px; margin-top: 12px; }
.member-ico { flex: none; width: 42px; height: 42px; border-radius: 13px; display: grid; place-items: center; font-size: 20px; background: linear-gradient(135deg, #ffe9c2, #ffd08a); }
.member-info { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
.member-info b { font-size: 14.5px; font-weight: 800; }
.member-info small { font-size: 12px; color: var(--muted); }
.btn-member {
  flex: none;
  min-height: 36px;
  padding: 0 12px;
  border-radius: 11px;
  background: var(--green-50);
  color: var(--green-700);
  font-size: 13px;
  font-weight: 700;
  transition: background 0.15s;
}
.btn-member:hover { background: #d6efe6; }

.form-card { margin-top: 12px; padding: 16px; }
.form-card h3 { font-size: 16px; font-weight: 800; }
.tip { margin-top: 5px; font-size: 13px; line-height: 1.65; color: var(--muted); overflow-wrap: anywhere; }
.tip b { color: var(--ink); }
.form-card form { margin-top: 12px; display: flex; flex-direction: column; gap: 10px; }
.inp {
  width: 100%;
  min-height: 46px;
  border-radius: 13px;
  border: 1px solid var(--line-strong);
  background: #fff;
  padding: 0 13px;
  font: inherit;
  font-size: 16px;
  color: var(--ink);
}
.inp::placeholder { color: #9aada7; }
.inp:focus { border-color: var(--green-600); outline: none; box-shadow: 0 0 0 3px rgba(10, 143, 116, 0.16); }
.fb-text { min-height: 96px; padding: 11px 13px; font-size: 14.5px; line-height: 1.6; resize: vertical; }
.err {
  font-size: 13.5px;
  font-weight: 600;
  color: #a33a22;
  background: var(--red-50);
  border-radius: 10px;
  padding: 8px 11px;
  line-height: 1.55;
}
.form-card .btn-secondary { min-height: 46px; }

.fb-types { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
.fb-type {
  min-height: 36px;
  padding: 0 14px;
  border-radius: 999px;
  border: 1px solid var(--line-strong);
  background: #fff;
  color: var(--ink-2);
  font-size: 13.5px;
  font-weight: 700;
  transition: all 0.15s;
}
.fb-type.on { background: var(--green-600); border-color: var(--green-600); color: #fff; }
.fb-list { margin-top: 14px; border-top: 1px dashed var(--line); padding-top: 12px; display: flex; flex-direction: column; gap: 10px; }
.fb-item { background: #f8fbfa; border: 1px solid var(--line-soft); border-radius: 12px; padding: 10px 12px; }
.fb-item-head { display: flex; align-items: center; flex-wrap: wrap; gap: 7px; }
.fb-time { margin-left: auto; font-size: 11.5px; color: var(--muted); font-variant-numeric: tabular-nums; }
.fb-content { margin-top: 6px; font-size: 13px; line-height: 1.65; overflow-wrap: anywhere; }
.fb-note { margin-top: 6px; font-size: 12px; color: var(--green-700); line-height: 1.6; }

.btn-logout {
  margin-top: 16px;
  width: 100%;
  min-height: 50px;
  border-radius: 16px;
  background: #fff;
  border: 1px solid #f0c5b9;
  color: #a33a22;
  font-size: 17px;
  font-weight: 700;
  transition: background 0.16s;
}
.btn-logout:hover { background: var(--red-50); }
.foot-note { margin-top: 12px; font-size: 12.5px; line-height: 1.7; color: var(--muted); text-align: center; }

.acc-rows { display: flex; flex-direction: column; }
.acc-row {
  display: flex; align-items: center; justify-content: space-between;
  width: 100%; padding: 12px 2px; font-size: 14px; font-weight: 600; color: var(--ink);
  border-top: 1px dashed var(--line);
}
.acc-row:first-child { border-top: none; }
.acc-link { font-size: 12.5px; font-weight: 700; color: var(--green-700); }
.delete-banner {
  display: block; width: 100%; text-align: left;
  background: var(--orange-100); color: #8a5408;
  font-size: 13px; font-weight: 600; line-height: 1.6;
  border: none; border-radius: 14px; padding: 12px 14px; margin-bottom: 12px;
}
</style>

