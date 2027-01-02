<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import * as api from '../api'
import type { HomeData, Term, User } from '../api'

const props = defineProps<{
  user: User
  /** GET /api/home 的只读汇总（读取不会创建会话） */
  home: HomeData
  /** 当前册错题数（角标）；null 表示尚未加载 */
  mistakeCount: number | null
}>()

const emit = defineEmits<{
  (e: 'start', payload: { grade: number; subject: string; topic: string; count?: number }): void
  (e: 'resume', sessionId: string): void
  (e: 'open-mistakes'): void
  (e: 'open-favorites'): void
  (e: 'open-notes'): void
  (e: 'open-report'): void
  (e: 'open-membership'): void
  (e: 'open-profile'): void
  (e: 'switch-volume', payload: { grade: number; term: Term }): void
  (e: 'open-volume-sheet'): void
  (e: 'edit-prefs'): void
  (e: 'refresh'): void
  (e: 'notify', text: string): void
}>()

const hour = new Date().getHours()
const greeting = hour < 5 ? '晚上好' : hour < 9 ? '早上好' : hour < 12 ? '上午好' : hour < 18 ? '下午好' : '晚上好'

const prefs = computed(() => props.home.prefs)
const term = computed<Term>(() => prefs.value?.term ?? 'up')
const grade = computed(() => prefs.value?.grade ?? 7)
const volLabel = computed(() => api.volumeLabel(grade.value, term.value))
const termText = computed(() => (term.value === 'up' ? '上册' : '下册'))
const active = computed(() => props.home.activeSession)
const stats = computed(() => props.home.stats)
const today = computed(() => props.home.today)
const subjects = computed(() => props.home.gradeSubjects)
const summary = computed(() => props.home.termSummary)
const hasRecords = computed(() => props.home.hasRecords)

// ---------- 公告条（缺陷 ①）：后台公告展示在学生端首页，可关闭；内容变化后重新出现
const NOTICE_KEY = 'xiaoju_notice_seen'
const notice = computed(() => props.home.notice)
function hashText(t: string): string {
  let h = 5381
  for (let i = 0; i < t.length; i++) h = ((h << 5) + h + t.charCodeAt(i)) >>> 0
  return h.toString(36)
}
const noticeClosed = ref(false)
try {
  noticeClosed.value = localStorage.getItem(NOTICE_KEY) === hashText(props.home.notice || '')
} catch {
  noticeClosed.value = false
}
const showNotice = computed(() => !!notice.value && !noticeClosed.value)
function closeNotice() {
  noticeClosed.value = true
  try {
    localStorage.setItem(NOTICE_KEY, hashText(props.home.notice || ''))
  } catch {
    /* 隐私模式下仅本次会话生效 */
  }
}

// ---------- 册别切换（分段按钮直切；左胶囊打开六册矩阵）
function switchTerm(t: Term) {
  if (t === term.value) return
  emit('switch-volume', { grade: grade.value, term: t })
}

// ---------- 学习数据三卡
const studyDays = computed(() => stats.value?.studyDays ?? 0)
const totalAttempts = computed(() => stats.value?.totalAttempts ?? 0)
const accuracyText = computed(() => {
  const a = stats.value?.accuracy ?? 0
  return totalAttempts.value ? Math.round(a * 100) + '%' : '—'
})

// ---------- 今日目标条
const goalDone = computed(() => today.value?.done ?? 0)
const goalTotal = computed(() => today.value?.goal ?? 15)
const goalPct = computed(() => (goalTotal.value ? Math.min(100, Math.round((goalDone.value / goalTotal.value) * 100)) : 0))
const goalDoneAll = computed(() => goalTotal.value > 0 && goalDone.value >= goalTotal.value)
const activeInVolume = computed(() => !!active.value && active.value.term === term.value)
const goalSub = computed(() => {
  if (active.value && !activeInVolume.value) {
    return '上次在 ' + api.volumeLabel(active.value.grade, active.value.term) + ' 有未完成练习，点击继续'
  }
  if (goalDoneAll.value) return volLabel.value + ' · 今日目标已完成，很棒！'
  return volLabel.value + ' · 还剩 ' + (today.value?.remaining ?? goalTotal.value) + ' 题'
})
function goalAction() {
  if (active.value) {
    emit('resume', active.value.id)
    return
  }
  startPreferred()
}

/** 无未完成会话时的「开始」：优先用已保存偏好（有题时），否则当前册第一张可练学科卡 */
function startPreferred() {
  const s = props.home.suggestion
  if (s && s.grade === grade.value && s.available > 0) {
    emit('start', { grade: s.grade, subject: s.subject, topic: '', count: Math.min(10, s.available) })
    return
  }
  const card = subjects.value.find((x) => x.available)
  if (card) emit('start', { grade: grade.value, subject: card.subject, topic: '' })
}

// ---------- 学科卡（2×2）
const SUBJECT_TONES = ['tone-orange', 'tone-green', 'tone-blue', 'tone-mint', 'tone-warm', 'tone-teal', 'tone-sand', 'tone-leaf']
function toneOf(subject: string): string {
  let h = 0
  for (let i = 0; i < subject.length; i++) h = (h * 31 + subject.charCodeAt(i)) >>> 0
  return SUBJECT_TONES[h % SUBJECT_TONES.length]
}
function cardPct(c: { attempted: number; questionCount: number }): number {
  return c.questionCount ? Math.min(100, Math.round((c.attempted / c.questionCount) * 100)) : 0
}
function pickSubject(subject: string, available: boolean) {
  if (!available) {
    emit('notify', '本册即将上线，换一册看看')
    return
  }
  emit('start', { grade: grade.value, subject, topic: '' })
}

// ---------- 四宫格工具
const tools = computed(() => [
  { key: 'mistakes', label: '错题重练', badge: props.mistakeCount ?? 0, tone: 'ic-red' },
  { key: 'favorites', label: '我的收藏', badge: props.home.overview.favoriteCount, tone: 'ic-orange' },
  { key: 'report', label: '成绩单', badge: 0, tone: 'ic-blue' },
  { key: 'notes', label: '考点速记', badge: 0, tone: 'ic-green' },
])
function openTool(key: string) {
  if (key === 'mistakes') emit('open-mistakes')
  else if (key === 'favorites') emit('open-favorites')
  else if (key === 'report') emit('open-report')
  else emit('open-notes')
}

// ---------- 会员条
const membership = ref<{ active: boolean; expiresAt: string | null } | null>(null)
onMounted(async () => {
  try {
    const m = await api.getMembershipMe()
    membership.value = { active: m.active, expiresAt: m.expiresAt }
  } catch {
    membership.value = null
  }
})
const memberActiveText = computed(() => {
  if (!membership.value?.active || !membership.value.expiresAt) return ''
  return '会员生效中 · 至 ' + membership.value.expiresAt.slice(0, 10)
})
</script>

<template>
  <div class="home">
    <!-- 公告条（缺陷 ① 修复：后台公告展示在学生端首页，可关闭） -->
    <div v-if="showNotice" class="notice" role="status">
      <svg class="n-ico" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 10v4a1 1 0 0 0 1 1h3l6 4V5L7 9H4a1 1 0 0 0-1 1z" /><path d="M17.5 8.5a5 5 0 0 1 0 7" /></svg>
      <span class="n-tag">公告</span>
      <p class="n-text">{{ notice }}</p>
      <button class="n-close" type="button" aria-label="关闭公告" @click="closeNotice">
        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18" /></svg>
      </button>
    </div>

    <!-- 品牌行 -->
    <div class="brand-row">
      <span class="mark" aria-hidden="true"></span>
      <div class="brand-text">
        <h1>小橘练习</h1>
      </div>
      <span class="brand-badge">初中 · 四选一</span>
      <button class="avatar" type="button" :aria-label="'进入「我的」，当前用户 ' + user.username" @click="emit('open-profile')">
        {{ user.username.slice(0, 1) }}
      </button>
    </div>

    <!-- 问候 -->
    <div class="hello">
      <h2>{{ greeting }}，{{ user.username }}</h2>
      <p v-if="hasRecords">今天也要加油呀 · 已连续学习 <b>{{ stats?.streak ?? 0 }}</b> 天</p>
      <p v-else>欢迎来到小橘练习，先选一册开始吧</p>
    </div>

    <!-- 册别选择器 VolBar -->
    <div class="volbar">
      <button class="vol-pill" type="button" :aria-label="'当前 ' + volLabel + '，打开六册矩阵'" @click="emit('open-volume-sheet')">
        <i class="vp-badge" aria-hidden="true">{{ volLabel }}</i>
        <span>{{ grade === 7 ? '七年级' : grade === 8 ? '八年级' : '九年级' }}</span>
        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6" /></svg>
      </button>
      <div class="vol-seg" role="group" aria-label="切换上 / 下册">
        <button type="button" :class="{ active: term === 'up', up: true }" :aria-pressed="term === 'up'" @click="switchTerm('up')">
          <i class="dot" aria-hidden="true"></i>上册 <small>9–1月</small>
        </button>
        <button type="button" :class="{ active: term === 'down', down: true }" :aria-pressed="term === 'down'" @click="switchTerm('down')">
          <i class="dot" aria-hidden="true"></i>下册 <small>2–7月</small>
        </button>
      </div>
    </div>

    <!-- 3 张学习数据卡 -->
    <div class="stat-cards">
      <div class="sc"><small>学习天数</small><b>{{ studyDays }}<i>天</i></b></div>
      <div class="sc"><small>做题数量</small><b>{{ totalAttempts }}<i>道</i></b></div>
      <div class="sc"><small>正确率</small><b>{{ accuracyText }}</b></div>
    </div>

    <!-- 今日目标条 -->
    <section class="goal" aria-label="今日目标">
      <div class="goal-main">
        <b class="g-title">今日目标 {{ goalDone }}/{{ goalTotal }} 题</b>
        <p class="g-sub">{{ goalSub }}</p>
        <div class="g-bar" role="img" :aria-label="'今日目标完成 ' + goalPct + '%'">
          <i :style="{ width: goalPct + '%' }"></i>
        </div>
      </div>
      <button class="g-btn" type="button" @click="goalAction">
        {{ active ? '继续' : '开始' }} ›
      </button>
    </section>

    <!-- 学科区（2×2） -->
    <div class="sec-head">
      <h2><i class="bar" aria-hidden="true"></i>{{ termText }} · 学科</h2>
      <span>{{ summary?.subjectCount ?? 0 }} 科 · 已练 {{ summary?.attempted ?? 0 }} 题</span>
    </div>
    <div class="subj-grid">
      <button
        v-for="c in subjects"
        :key="c.subject"
        type="button"
        class="subj-card"
        :class="{ empty: !c.available }"
        :aria-label="c.available ? '练习' + volLabel + c.subject + '，共 ' + c.questionCount + ' 题' : c.subject + '本册即将上线'"
        @click="pickSubject(c.subject, c.available)"
      >
        <span class="sj-head">
          <i class="sj-ico" :class="toneOf(c.subject)" aria-hidden="true">{{ c.subject.slice(0, 1) }}</i>
          <span class="sj-name">
            <b>{{ c.subject }}</b>
            <small>{{ c.questionCount }} 题 · {{ c.topicCount }} 章</small>
          </span>
        </span>
        <template v-if="c.available">
          <span class="sj-bar" aria-hidden="true"><i :style="{ width: cardPct(c) + '%' }"></i></span>
          <span class="sj-foot">
            <small class="sj-num">{{ c.attempted }}/{{ c.questionCount }}</small>
            <span class="sj-go">去练习 ›</span>
          </span>
        </template>
        <span v-else class="sj-soon">即将上线</span>
      </button>
    </div>

    <!-- 四宫格工具 -->
    <div class="tools">
      <button v-for="t in tools" :key="t.key" type="button" class="tool" @click="openTool(t.key)">
        <span class="t-badge" v-if="t.badge > 0">{{ t.badge > 99 ? '99+' : t.badge }}</span>
        <i class="t-ico" :class="t.tone" aria-hidden="true">
          <svg v-if="t.key === 'mistakes'" width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M6 6l12 12M18 6 6 18" /></svg>
          <svg v-else-if="t.key === 'favorites'" width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"><path d="m12 3.5 2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.9l-5.2 2.7 1-5.8-4.3-4.1 5.9-.9z" /></svg>
          <svg v-else-if="t.key === 'report'" width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 4.5h14v15H5z" /><path d="M8.5 9h7M8.5 12.5h7M8.5 16h4" /></svg>
          <svg v-else width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 4.5h9a3 3 0 0 1 3 3V21H8a3 3 0 0 1-3-3z" /><path d="M17 7.5h2a2 2 0 0 1 2 2V21" /><path d="M9 9.5h5M9 13h5" /></svg>
        </i>
        <b>{{ t.label }}</b>
      </button>
    </div>

    <!-- 会员条 -->
    <button class="member" type="button" @click="emit('open-membership')">
      <i class="m-ico" aria-hidden="true">会</i>
      <span class="m-text">
        <b>{{ memberActiveText || '开通会员' }}</b>
        <small>{{ memberActiveText ? '全科题库与学习报告已解锁' : '解锁全部学科题库与学习报告' }}</small>
      </span>
      <span class="m-go">去看看 ›</span>
    </button>
  </div>
</template>

<style scoped>
.home { display: block; }

/* ---------- 公告条 */
.notice {
  display: flex; align-items: center; gap: 7px; margin: 2px 0 10px; padding: 8px 10px;
  border-radius: 12px; background: var(--orange-100); color: #7a5214; border: 1px solid #f3ddb4;
}
.n-ico { flex: none; }
.n-tag { flex: none; font-size: 12px; font-weight: 800; }
.n-text { flex: 1; min-width: 0; font-size: 12.5px; line-height: 1.5; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.n-close { flex: none; width: 26px; height: 26px; border-radius: 50%; display: grid; place-items: center; color: #7a5214; }
.n-close:hover { background: rgba(122, 82, 20, 0.1); }

/* ---------- 品牌行 */
.brand-row { display: flex; align-items: center; gap: 9px; padding: 2px 0 4px; }
.mark {
  position: relative; width: 38px; height: 38px; flex: none; border-radius: 50%;
  background: radial-gradient(circle at 34% 30%, #ffc56b, #ff9a1f 72%);
  box-shadow: 0 6px 14px -8px rgba(238, 134, 20, 0.85);
}
.mark::after {
  content: ""; position: absolute; top: -4px; right: 3px; width: 16px; height: 10px;
  border-radius: 100% 0 100% 0; background: linear-gradient(135deg, #2aa06c, #167a52); transform: rotate(12deg);
}
.brand-text h1 { font-size: 19px; font-weight: 800; color: #142F30; letter-spacing: 0.3px; }
.brand-badge { font-size: 11.5px; font-weight: 700; color: #b3660a; background: var(--orange-100); padding: 3px 9px; border-radius: 999px; }
.avatar {
  margin-left: auto; width: 38px; height: 38px; flex: none; border-radius: 50%;
  background: linear-gradient(140deg, #ffb04a, #ee8614); color: #fff;
  font-size: 16px; font-weight: 800; display: grid; place-items: center;
  box-shadow: 0 6px 12px -6px rgba(238, 134, 20, 0.7);
}
.avatar:active { transform: scale(0.96); }

/* ---------- 问候 */
.hello { padding: 10px 0 4px; }
.hello h2 { font-size: 22px; font-weight: 800; color: #142F30; line-height: 1.3; }
.hello p { margin-top: 3px; font-size: 13px; color: var(--muted); }
.hello p b { color: #ee8614; font-weight: 800; }

/* ---------- VolBar */
.volbar { display: flex; align-items: center; gap: 9px; margin: 12px 0 4px; }
.vol-pill {
  display: inline-flex; align-items: center; gap: 7px; min-height: 44px; padding: 4px 12px 4px 5px;
  border-radius: 16px; background: #fff; border: 1px solid var(--line); flex: none;
}
.vp-badge {
  font-style: normal; min-width: 34px; min-height: 34px; padding: 0 6px; border-radius: 12px;
  display: grid; place-items: center; background: #0b5c46; color: #fff; font-size: 13px; font-weight: 800;
}
.vol-pill > span { font-size: 13.5px; font-weight: 700; color: #142F30; }
.vol-pill svg { color: var(--muted); }
.vol-seg {
  flex: 1; min-width: 0; display: grid; grid-template-columns: 1fr 1fr; gap: 3px; padding: 3px;
  background: #eef3f0; border-radius: 16px;
}
.vol-seg button {
  display: inline-flex; align-items: center; justify-content: center; gap: 4px; min-height: 38px;
  border-radius: 13px; font-size: 13px; font-weight: 700; color: var(--muted);
  transition: background 0.2s, color 0.2s, box-shadow 0.2s;
}
.vol-seg button small { font-size: 10.5px; font-weight: 600; opacity: 0.8; }
.vol-seg .dot { width: 6px; height: 6px; border-radius: 50%; background: currentColor; opacity: 0.55; }
.vol-seg button.active.up { background: #fff; color: #f08a12; box-shadow: 0 3px 8px -3px rgba(18, 51, 44, 0.25); }
.vol-seg button.active.up .dot { background: #f08a12; opacity: 1; }
.vol-seg button.active.down { background: #fff; color: #1c9a72; box-shadow: 0 3px 8px -3px rgba(18, 51, 44, 0.25); }
.vol-seg button.active.down .dot { background: #1c9a72; opacity: 1; }

/* ---------- 数据三卡 */
.stat-cards { display: grid; grid-template-columns: repeat(3, 1fr); gap: 9px; margin-top: 12px; }
.sc { background: #fff; border: 1px solid var(--line); border-radius: 16px; padding: 11px 12px 10px; }
.sc small { display: flex; align-items: center; gap: 5px; font-size: 11.5px; color: var(--muted); }
.sc small::before { content: ""; width: 6px; height: 6px; border-radius: 50%; background: #f08a12; }
.sc:nth-child(2) small::before { background: #12a583; }
.sc:nth-child(3) small::before { background: #386bc2; }
.sc b { display: block; margin-top: 4px; font-size: 22px; font-weight: 800; color: #142F30; line-height: 1.15; font-variant-numeric: tabular-nums; }
.sc b i { font-style: normal; font-size: 12px; font-weight: 700; color: var(--muted); margin-left: 2px; }

/* ---------- 今日目标条 */
.goal {
  display: flex; align-items: center; gap: 12px; margin-top: 12px; padding: 14px 14px 13px 16px;
  border-radius: 20px; color: #fff; background: linear-gradient(135deg, #0d6b52 0%, #0b5c46 70%, #094a39 100%);
  box-shadow: 0 16px 30px -18px rgba(6, 90, 73, 0.75);
}
.goal-main { flex: 1; min-width: 0; }
.g-title { display: block; font-size: 16.5px; font-weight: 800; letter-spacing: 0.2px; }
.g-sub { margin-top: 3px; font-size: 12px; color: rgba(255, 255, 255, 0.82); overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.g-bar { display: block; height: 7px; margin-top: 9px; border-radius: 99px; background: rgba(255, 255, 255, 0.2); overflow: hidden; }
.g-bar i { display: block; height: 100%; border-radius: 99px; background: #ffab43; transition: width 0.3s ease; }
.g-btn {
  flex: none; min-height: 44px; padding: 0 16px; border-radius: 999px; background: #f08a12; color: #fff;
  font-size: 14.5px; font-weight: 800; box-shadow: 0 8px 16px -8px rgba(240, 138, 18, 0.8);
}
.g-btn:active { transform: scale(0.97); }

/* ---------- 学科区 */
.sec-head { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; margin: 18px 2px 9px; }
.sec-head h2 { display: flex; align-items: center; gap: 7px; font-size: 16.5px; font-weight: 800; color: #142F30; }
.sec-head .bar { width: 4px; height: 15px; border-radius: 99px; background: #f08a12; }
.sec-head span { font-size: 12px; color: var(--muted); font-variant-numeric: tabular-nums; text-align: right; }
.subj-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 9px; }
.subj-card {
  position: relative; display: flex; flex-direction: column; gap: 8px; min-height: 108px;
  padding: 12px 12px 10px; border-radius: 18px; background: #fff; border: 1px solid var(--line);
  text-align: left; transition: transform 0.12s, border-color 0.16s, box-shadow 0.16s;
}
.subj-card:hover { border-color: #b9d8cd; box-shadow: 0 10px 22px -18px rgba(18, 51, 44, 0.55); }
.subj-card:active { transform: scale(0.985); }
.subj-card.empty { background: #f4f7f5; border-style: dashed; border-color: #d7e2dc; }
.sj-head { display: flex; align-items: center; gap: 9px; }
.sj-ico { width: 38px; height: 38px; flex: none; border-radius: 12px; display: grid; place-items: center; font-size: 17px; font-weight: 800; color: #fff; }
.subj-card.empty .sj-ico { background: #dfe8e4 !important; color: #9fb0a9; }
.sj-name { min-width: 0; }
.sj-name b { display: block; font-size: 14.5px; font-weight: 800; color: #142F30; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.subj-card.empty .sj-name b { color: #9fb0a9; }
.sj-name small { display: block; margin-top: 1px; font-size: 11.5px; color: var(--muted); font-variant-numeric: tabular-nums; }
.sj-bar { display: block; height: 5px; border-radius: 99px; background: #e9f0ec; overflow: hidden; }
.sj-bar i { display: block; height: 100%; border-radius: 99px; background: linear-gradient(90deg, #0a8f74, #38b894); transition: width 0.3s ease; }
.sj-foot { display: flex; align-items: center; justify-content: space-between; gap: 6px; }
.sj-num { font-size: 11.5px; color: var(--muted); font-variant-numeric: tabular-nums; }
.sj-go { font-size: 12.5px; font-weight: 800; color: #0a8f74; }
.sj-soon {
  align-self: flex-start; margin-top: auto; font-size: 12px; font-weight: 700;
  color: #9fb0a9; background: #fff; border: 1px dashed #d7e2dc; padding: 3px 10px; border-radius: 999px;
}

.tone-orange { background: linear-gradient(140deg, #ffb04a, #ee8614); }
.tone-green { background: linear-gradient(140deg, #12a583, #006C58); }
.tone-blue { background: linear-gradient(140deg, #5b8de0, #386BC2); }
.tone-mint { background: linear-gradient(140deg, #3dbfa0, #0a8f74); }
.tone-warm { background: linear-gradient(140deg, #f08a6a, #CA5036); }
.tone-teal { background: linear-gradient(140deg, #2f9aa8, #0f6c78); }
.tone-sand { background: linear-gradient(140deg, #d9a441, #b0761a); }
.tone-leaf { background: linear-gradient(140deg, #6bb06b, #3d8a3d); }

/* ---------- 四宫格工具 */
.tools { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; margin-top: 16px; }
.tool {
  position: relative; display: flex; flex-direction: column; align-items: center; gap: 5px;
  padding: 12px 4px 10px; border-radius: 16px; background: #fff; border: 1px solid var(--line);
  transition: transform 0.12s, border-color 0.16s;
}
.tool:active { transform: scale(0.96); }
.t-badge {
  position: absolute; top: -6px; right: 10%; min-width: 18px; height: 18px; padding: 0 5px;
  border-radius: 999px; background: #e34d3d; color: #fff; font-size: 10.5px; font-weight: 800;
  display: grid; place-items: center; font-variant-numeric: tabular-nums;
}
.t-ico { width: 36px; height: 36px; border-radius: 12px; display: grid; place-items: center; }
.ic-red { background: var(--red-50); color: var(--red-600); }
.ic-orange { background: var(--orange-100); color: #c66f0b; }
.ic-blue { background: #eaf1fd; color: #386bc2; }
.ic-green { background: #D6F2E5; color: #006C58; }
.tool b { font-size: 11.5px; font-weight: 700; color: #142F30; }

/* ---------- 会员条 */
.member {
  display: flex; align-items: center; gap: 11px; width: 100%; margin-top: 16px; padding: 12px 14px;
  border-radius: 18px; background: linear-gradient(135deg, #fff4e2, #fdeeda); border: 1px solid #f3ddb4;
  text-align: left; transition: transform 0.12s;
}
.member:active { transform: scale(0.99); }
.m-ico {
  flex: none; width: 40px; height: 40px; border-radius: 13px; display: grid; place-items: center;
  background: linear-gradient(135deg, #f5a623, #ee8614); color: #fff; font-size: 17px; font-weight: 800;
}
.m-text { flex: 1; min-width: 0; }
.m-text b { display: block; font-size: 14.5px; font-weight: 800; color: #7a4a08; }
.m-text small { display: block; margin-top: 1px; font-size: 11.5px; color: #a3762c; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.m-go { flex: none; font-size: 13px; font-weight: 800; color: #b3660a; }
</style>
