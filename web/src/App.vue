<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import * as api from './api'
import type { HomeData, MetaResponse, PracticeSession, PublicQuestion, SessionResult, User } from './api'
import HomeView from './components/HomeView.vue'
import PracticeView from './components/PracticeView.vue'
import MistakeBook from './components/MistakeBook.vue'
import FavoriteList from './components/FavoriteList.vue'
import NotesView from './components/NotesView.vue'
import LoginView from './components/LoginView.vue'
import ProfileView from './components/ProfileView.vue'
import MembershipView from './components/MembershipView.vue'
import ConsentView from './components/ConsentView.vue'
import LegalDocView from './components/LegalDocView.vue'
import AccountView from './components/AccountView.vue'
import SetupView from './components/SetupView.vue'
import FocusQuiz from './components/FocusQuiz.vue'
import ResultView from './components/ResultView.vue'
import QuizSession from './components/QuizSession.vue'
import VolumeSheet from './components/VolumeSheet.vue'
import ReportView from './components/ReportView.vue'

type Tab = 'home' | 'practice' | 'mistakes' | 'notes' | 'profile'

interface PracticePreset {
  grade: number
  subject: string
  topic: string
  topics?: string[]
  count?: number
  nonce: number
}

const GRADE_NAME: Record<number, string> = { 7: '七年级', 8: '八年级', 9: '九年级' }

const tab = ref<Tab>('home')
/** 首页快捷入口进入的收藏子视图 / 我的进入的会员中心、账号与数据、合规文档子视图 / 成绩单（不占底部导航位置） */
const subview = ref<'favorites' | 'membership' | 'account' | 'legal' | 'report' | null>(null)
/** 正在查看的合规文档类型与来源（返回时回到对应界面） */
const legalType = ref('terms')
const legalFrom = ref<'guest' | 'consent' | 'account' | 'profile'>('profile')
/** 未登录时从登录页打开合规文档 */
const guestDoc = ref<string | null>(null)
/** 首次登录合规同意：未同意当前版本协议与隐私政策时全屏拦截 */
const consentNeeded = ref(false)
/** 当前登录用户；null 表示未登录（只显示登录页，不渲染主界面和 KeepAlive 缓存） */
const user = ref<User | null>(null)
const authChecked = ref(false)
const meta = ref<MetaResponse | null>(null)
const metaError = ref('')
const favoriteIds = ref<string[]>([])
const home = ref<HomeData | null>(null)
const homeLoading = ref(false)
const homeError = ref('')
/** 当前册错题数（首页角标，按当前年级 + 册别统计） */
const mistakeCount = ref<number | null>(null)
const practicePreset = ref<PracticePreset | null>(null)
/** 六册矩阵面板（首页 / 速记等入口共用） */
const volSheetOpen = ref(false)
const volBusy = ref(false)
/** 正在专注答题的会话（创建或续练后进入；不占底部导航） */
const focus = ref<PracticeSession | null>(null)
/** 本次练习结果页；保留到用户离开结果页，错题重练返回时还能看到 */
const result = ref<SessionResult | null>(null)
/** 结果页「错题重练」：复用原来的逐题练习流程（/api/attempts，答对移出错题本） */
const replaying = ref<{ questions: PublicQuestion[]; label: string } | null>(null)
/** 已在首页/「我的」里点「换一科」时显示设置页编辑偏好 */
const setupEdit = ref(false)
let presetNonce = 0
let homeSeq = 0
const toastText = ref('')
const bootText = ref('正在检查登录状态…')
let toastTimer: ReturnType<typeof setTimeout> | undefined

const tabItems: { key: Tab; label: string }[] = [
  { key: 'home', label: '首页' },
  { key: 'practice', label: '练习' },
  { key: 'mistakes', label: '错题本' },
  { key: 'notes', label: '速记' },
  { key: 'profile', label: '我的' },
]

const iconPaths: Record<Tab, string[]> = {
  home: ['M3.5 11.5 12 4l8.5 7.5', 'M5.5 10v10h13V10', 'M10 20v-5.5h4V20'],
  practice: ['M12 20h9', 'M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4z'],
  mistakes: ['M6 4.5A1.5 1.5 0 0 1 7.5 3h9A1.5 1.5 0 0 1 18 4.5V21l-6-3.5L6 21z', 'm10 9 4 4M14 9l-4 4'],
  notes: ['M5 4.5h9a3 3 0 0 1 3 3V21H8a3 3 0 0 1-3-3z', 'M17 7.5h2a2 2 0 0 1 2 2V21', 'M9 9.5h5M9 13h5'],
  profile: ['M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8z', 'M4.5 20a7.5 7.5 0 0 1 15 0'],
}

/** 首次进入的偏好引导：全屏，不显示底部导航（避免还没设置起点就切去别的页） */
const onboarding = computed(
  () => !!user.value && tab.value === 'home' && !focus.value && !replaying.value && !result.value && !setupEdit.value && !!home.value?.needsOnboarding,
)

/** 专注答题 / 错题重练回放 / 结果页 / 首次引导 / 子视图：全屏，不显示全局品牌头与底部导航 */
const immersive = computed(
  () => !!(focus.value || replaying.value || result.value || onboarding.value || subview.value !== null || consentNeeded.value),
)

/** 错题本 / 速记 / 我的 沿用全局品牌头；首页自带问候栏，练习设置页自带页面头 */
const showTop = computed(
  () => !immersive.value && (tab.value === 'mistakes' || tab.value === 'notes' || tab.value === 'profile'),
)

const replayLabel = computed(() => {
  if (!replaying.value) return ''
  const r = result.value
  if (r) return (GRADE_NAME[r.grade] ?? r.grade + '年级') + r.subject + ' · 错题重练'
  return '错题重练'
})

// ---------- P4-A：当前册别（首页 / 成绩单共用展示口径）
const currentTerm = computed<api.Term>(() => home.value?.prefs?.term ?? 'up')
const currentGrade = computed(() => home.value?.prefs?.grade ?? 7)
const currentVolumeLabel = computed(() => api.volumeLabel(currentGrade.value, currentTerm.value))
const volumeState = computed(() => {
  const p = home.value?.prefs
  return p ? { grade: p.grade, term: p.term } : null
})

function showToast(text: string, ms = 2200) {
  toastText.value = text
  if (toastTimer) clearTimeout(toastTimer)
  toastTimer = setTimeout(() => (toastText.value = ''), ms)
}

async function refreshMeta(silent = true, term?: api.Term) {
  try {
    meta.value = await api.getMeta(term)
    metaError.value = ''
  } catch (e) {
    if (!silent || !meta.value) metaError.value = (e as Error).message || '题库加载失败'
  }
}

async function refreshFavorites() {
  try {
    const r = await api.getFavorites()
    favoriteIds.value = r.items.map((i) => i.id)
  } catch {
    /* 收藏角标非关键路径，失败不打断 */
  }
}

/** 当前册错题数（按已保存册别统计；失败时显示为无角标） */
async function loadMistakeCount() {
  const p = home.value?.prefs
  if (!p) {
    mistakeCount.value = null
    return
  }
  try {
    const r = await api.getMistakes(p.grade, p.term)
    mistakeCount.value = r.items.length
  } catch {
    mistakeCount.value = null
  }
}

/**
 * 加载首页只读汇总（GET /api/home）。该接口不会创建会话、不会写偏好。
 * silent=true 时保留旧数据，不出现整页骨架；首次加载或强制刷新时才显示骨架/错误态。
 */
async function loadHome(silent = false) {
  if (!user.value) return
  const seq = ++homeSeq
  if (!silent || !home.value) homeLoading.value = true
  if (!silent) homeError.value = ''
  // 并行刷新题库统计、收藏与错题角标（互不阻塞；首页数据失败不影响这些）
  refreshMeta(true, home.value?.prefs?.term)
  refreshFavorites()
  try {
    const data = await api.getHome()
    if (seq !== homeSeq) return
    home.value = data
    homeError.value = ''
    loadMistakeCount()
  } catch (e) {
    if (seq !== homeSeq) return
    const msg = (e as Error).message || '首页数据加载失败'
    if (!home.value) homeError.value = msg
    else showToast(msg)
  } finally {
    if (seq === homeSeq) homeLoading.value = false
  }
}

/** 答题 / 移出错题 / 收藏变化后静默刷新学习数据（不打断当前界面） */
function refreshLearning() {
  loadHome(true)
}

/** 首页/结果页入口：带上预选进入练习设置页（不直接创建会话） */
function openPractice(p: { grade: number; subject: string; topic: string; topics?: string[]; count?: number }) {
  practicePreset.value = {
    grade: p.grade,
    subject: p.subject,
    topic: p.topic,
    topics: p.topics,
    count: p.count,
    nonce: ++presetNonce,
  }
  subview.value = null
  tab.value = 'practice'
  window.scrollTo(0, 0)
}

function openLegal(type: string, from: 'guest' | 'consent' | 'account' | 'profile') {
  legalType.value = type
  legalFrom.value = from
  if (from === 'guest') guestDoc.value = type
  else subview.value = 'legal'
  window.scrollTo(0, 0)
}

function closeLegal() {
  guestDoc.value = null
  // 缺陷 ③：从「账号与数据」打开合规文档，返回时必须回到「账号与数据」，而不是掉回「我的」
  subview.value = legalFrom.value === 'account' ? 'account' : null
  window.scrollTo(0, 0)
}

// ---------- P4-A 册别切换（VolBar 分段直切 / 六册矩阵面板确认）
function openVolumeSheet() {
  volSheetOpen.value = true
}

async function switchVolume(v: { grade: number; term: api.Term }) {
  const cur = home.value?.prefs
  if (cur && cur.grade === v.grade && cur.term === v.term) {
    volSheetOpen.value = false
    return
  }
  volBusy.value = true
  try {
    await api.putPrefs({ grade: v.grade, term: v.term })
    volSheetOpen.value = false
    await loadHome(true)
    showToast('已切换到 ' + api.volumeFullName(v.grade, v.term))
    window.scrollTo(0, 0)
  } catch (e) {
    showToast((e as Error).message || '切换失败，请重试')
  } finally {
    volBusy.value = false
  }
}

/** 从六册矩阵进入「调整首选学科」（SetupView 编辑态） */
function editPrefsFromSheet() {
  volSheetOpen.value = false
  setupEdit.value = true
}

/** 登录后检查首次同意：未同意当前版本 terms+privacy 时全屏拦截（加载失败不拦截） */
async function checkConsent() {
  try {
    const acc = await api.getMeAccount()
    consentNeeded.value = !acc.allAgreed
  } catch {
    consentNeeded.value = false
  }
}

function openFavorites() {
  subview.value = 'favorites'
  refreshFavorites()
  loadHome(true)
}

/** 清空上一个登录用户的界面数据（登出 / 换账号时调用） */
function resetSession() {
  homeSeq++
  meta.value = null
  metaError.value = ''
  favoriteIds.value = []
  home.value = null
  homeLoading.value = false
  homeError.value = ''
  mistakeCount.value = null
  practicePreset.value = null
  focus.value = null
  result.value = null
  replaying.value = null
  setupEdit.value = false
  subview.value = null
  consentNeeded.value = false
  guestDoc.value = null
  volSheetOpen.value = false
  tab.value = 'home'
  // 清掉上一条提示，避免退出后重新登录时又弹出上一个账号的提示
  if (toastTimer) clearTimeout(toastTimer)
  toastText.value = ''
}

function onAuthed(u: User, isNew: boolean) {
  resetSession()
  user.value = u
  if (isNew) showToast('已创建账号，用户名 ' + u.username + '，可在「我的」里修改')
  checkConsent()
}

function onUserUpdated(u: User) {
  user.value = u
}

async function doLogout() {
  await api.logout()
  resetSession()
  user.value = null
}

/** api.ts 收到 401 时派发 xiaoju:logout（会话过期 / 被注销），这里回到登录页 */
function onForcedLogout() {
  if (!user.value) return
  resetSession()
  user.value = null
  showToast('登录已过期，请重新登录')
}

/** 读取微信授权回调落地页（/wechat/callback?ticket=... 或 ?error=...）的参数 */
function readWechatCallback(): { ticket: string; error: string } | null {
  if (window.location.pathname !== '/wechat/callback') return null
  const params = new URLSearchParams(window.location.search)
  return { ticket: params.get('ticket') || '', error: params.get('error') || '' }
}

onMounted(async () => {
  window.addEventListener('xiaoju:logout', onForcedLogout)
  let notice = ''
  let noticeMs = 2200
  const cb = readWechatCallback()
  if (cb) {
    bootText.value = '正在完成微信登录…'
    // 立刻清掉地址栏里的 ticket / error，避免留在历史记录里被再次打开或转发
    window.history.replaceState(null, '', '/')
    if (cb.error) {
      notice = cb.error
      noticeMs = 4500
    } else if (cb.ticket) {
      try {
        // 用一次性 ticket 换取会话 token：token 只存 localStorage，不出现在 URL 里
        const r = await api.wechatExchange(cb.ticket)
        api.setToken(r.token)
        resetSession()
        user.value = r.user
        if (r.isNew) notice = '已创建账号，用户名 ' + r.user.username + '，可在「我的」里修改'
        checkConsent()
      } catch (e) {
        notice = (e as Error).message || '微信登录失败，请重新扫码'
        noticeMs = 4500
      }
    } else {
      notice = '登录请求无效，请重新发起微信登录'
      noticeMs = 4500
    }
  } else if (api.getToken()) {
    try {
      user.value = (await api.getMe()).user
      checkConsent()
    } catch {
      api.clearToken()
      user.value = null
    }
  }
  authChecked.value = true
  if (notice) showToast(notice, noticeMs)
})

onUnmounted(() => {
  window.removeEventListener('xiaoju:logout', onForcedLogout)
  if (toastTimer) clearTimeout(toastTimer)
})

// 登录后加载该用户的学习数据
watch(user, (u) => {
  if (u) loadHome()
})

watch(tab, (t) => {
  if (!user.value) return
  // 收藏子视图只在首页有效；会员中心只在「我的」有效，切走时关闭
  if (subview.value === 'favorites' && (t !== 'home' || focus.value || result.value || replaying.value)) subview.value = null
  if ((subview.value === 'membership' || subview.value === 'account' || subview.value === 'legal' || subview.value === 'report') && t !== 'profile') subview.value = null
  if (t === 'home') {
    // 从其它页回到首页时静默刷新（不闪骨架）
    loadHome(true)
  } else if (t === 'practice' || t === 'mistakes' || t === 'notes') {
    refreshMeta(true, home.value?.prefs?.term)
  }
})

// ---------- 首次设置 / 修改偏好
async function onPrefsSaved() {
  setupEdit.value = false
  tab.value = 'home'
  subview.value = null
  window.scrollTo(0, 0)
  await loadHome()
}

// ---------- 练习会话
function enterFocus(s: PracticeSession) {
  result.value = null
  replaying.value = null
  focus.value = s
  window.scrollTo(0, 0)
}

/** 练习设置页点击「开始练习」后：后端已创建会话并冻结题序 */
function onSessionStarted(s: PracticeSession) {
  enterFocus(s)
}

/** 首页「继续练习」：按会话 id 取回题序与作答进度 */
async function resumeSession(sessionId: string) {
  try {
    const s = await api.getPracticeSession(sessionId)
    if (s.status === 'active') {
      enterFocus(s)
    } else {
      showToast('这次练习已经结束，可以在结果里查看，或重新开始一组')
      await loadHome(true)
    }
  } catch (e) {
    showToast((e as Error).message || '读取练习失败，请重试')
    await loadHome(true)
  }
}

function onFocusExit() {
  focus.value = null
  tab.value = 'home'
  window.scrollTo(0, 0)
  loadHome(true)
}

function onFocusAbandoned() {
  focus.value = null
  tab.value = 'home'
  window.scrollTo(0, 0)
  showToast('已放弃本次练习，不计入学习记录')
  loadHome(true)
}

/** 全部答完（或提前查看）：从后端取本次结果统计 */
async function onSessionCompleted(sessionId: string) {
  try {
    const r = await api.getSessionResult(sessionId)
    result.value = r
    replaying.value = null
  } catch (e) {
    result.value = null
    showToast((e as Error).message || '结果加载失败，请回首页重试')
  } finally {
    focus.value = null
    tab.value = 'home'
    window.scrollTo(0, 0)
    loadHome(true)
  }
}

function closeResult() {
  result.value = null
  replaying.value = null
  tab.value = 'home'
  window.scrollTo(0, 0)
  loadHome(true)
}

/** 结果页「错题重练」：进入逐题练习回放（旧接口，答对移出错题本），返回后仍回到本次结果页 */
function onRetryWrong(list: PublicQuestion[]) {
  if (!list.length) return
  replaying.value = { questions: list, label: '错题重练' }
  window.scrollTo(0, 0)
}

function closeReplay() {
  replaying.value = null
  window.scrollTo(0, 0)
  loadHome(true)
  refreshFavorites()
}

/** 结果页「再练一组」：带着同样的年级/学科/知识点/题量回到练习设置页（可改后再开始） */
function onRetryGroup(p: { grade: number; subject: string; topics: string[]; count: number }) {
  const hadResult = !!result.value
  result.value = null
  replaying.value = null
  openPractice({ grade: p.grade, subject: p.subject, topic: '', topics: p.topics, count: p.count })
  // 从结果页进入「再练一组」后，若在设置页想返回，没有历史栈可退，这里只做数据刷新
  if (hadResult) refreshLearning()
}

/** 成绩单空态「去练一组」：关掉成绩单回练习设置 */
function closeReportAndPractice() {
  subview.value = null
  tab.value = 'practice'
  window.scrollTo(0, 0)
}

async function toggleFavorite(q: PublicQuestion) {
  const has = favoriteIds.value.includes(q.id)
  favoriteIds.value = has ? favoriteIds.value.filter((id) => id !== q.id) : [...favoriteIds.value, q.id]
  try {
    if (has) await api.removeFavorite(q.id)
    else await api.addFavorite(q.id)
    showToast(has ? '已取消收藏' : '已收藏，可在首页「我的收藏」里练习')
    refreshLearning()
  } catch (e) {
    favoriteIds.value = has ? [...favoriteIds.value, q.id] : favoriteIds.value.filter((id) => id !== q.id)
    showToast((e as Error).message || '操作失败，请重试')
  }
}
</script>

<template>
  <div class="app" :class="{ guest: !user, immersive }">
    <div v-if="!authChecked" class="boot" role="status">
      <span class="spinner" aria-hidden="true"></span>
      {{ bootText }}
    </div>

    <LegalDocView
      v-else-if="!user && guestDoc"
      :key="guestDoc"
      :doc-type="guestDoc"
      @back="guestDoc = null"
    />
    <LoginView v-else-if="!user" @authed="onAuthed" @open-legal="(t: string) => openLegal(t, 'guest')" />

    <template v-else>
      <header v-if="showTop" class="top">
        <div class="brand">
          <span class="mark" aria-hidden="true"></span>
          <div class="brand-text">
            <h1>小橘练习</h1>
            <p>初中四选一 · 刷题</p>
          </div>
        </div>
        <span class="badge">测试版</span>
      </header>

      <main class="stage">
        <!-- 首次登录合规同意：不可跳过（查看文档后返回继续） -->
        <ConsentView
          v-if="consentNeeded && subview !== 'legal'"
          @agreed="consentNeeded = false"
          @logout="doLogout"
          @open-doc="(t: string) => openLegal(t, 'consent')"
          @notify="showToast"
        />
        <LegalDocView
          v-else-if="subview === 'legal'"
          :key="legalType"
          :doc-type="legalType"
          @back="closeLegal"
        />

        <section v-else-if="metaError && !meta" class="state">
          <div class="ico warm" aria-hidden="true">!</div>
          <h3>题库加载失败</h3>
          <p>{{ metaError }}</p>
          <div class="actions"><button class="btn-secondary" type="button" @click="loadHome()">重试</button></div>
        </section>

        <!-- 专注答题：全屏，不显示底部导航 -->
        <FocusQuiz
          v-else-if="focus"
          :key="focus.id"
          :session="focus"
          :favorite-ids="favoriteIds"
          @toggle-favorite="toggleFavorite"
          @exit="onFocusExit"
          @completed="onSessionCompleted"
          @abandoned="onFocusAbandoned"
          @notify="showToast"
        />

        <!-- 结果页错题重练回放：复用原逐题练习流程（/api/attempts） -->
        <template v-else-if="replaying">
          <div class="replay-head">
            <button class="back" type="button" @click="closeReplay">← 返回练习结果</button>
            <span class="tag warm">共 {{ replaying.questions.length }} 题</span>
          </div>
          <QuizSession
            :key="replaying.label + replaying.questions.length"
            :questions="replaying.questions"
            :favorite-ids="favoriteIds"
            mode="mistakes"
            :label="replayLabel"
            @toggle-favorite="toggleFavorite"
            @answered="refreshLearning"
            @finished="refreshLearning"
            @exit="closeReplay"
            @refresh="refreshLearning"
          />
        </template>

        <!-- 本次练习结果 -->
        <ResultView
          v-else-if="result"
          :result="result"
          @retry-wrong="onRetryWrong"
          @retry-group="onRetryGroup"
          @home="closeResult"
        />

        <!-- 修改起点/偏好 -->
        <SetupView v-else-if="setupEdit && home" :home="home" edit @saved="onPrefsSaved" @cancel="setupEdit = false" @open-volume-sheet="openVolumeSheet" />

        <!-- 首次进入：新用户引导设置 -->
        <SetupView
          v-else-if="tab === 'home' && home && home.needsOnboarding"
          :home="home"
          @saved="onPrefsSaved"
          @open-volume-sheet="openVolumeSheet"
        />

        <!-- 首页加载中：骨架屏（不闪题目、不显示假数据） -->
        <div v-else-if="tab === 'home' && !home" class="home-loading" aria-live="polite">
          <template v-if="homeError">
            <section class="state">
              <div class="ico warm" aria-hidden="true">!</div>
              <h3>首页加载失败</h3>
              <p>{{ homeError }}</p>
              <div class="actions"><button class="btn-secondary" type="button" @click="loadHome()">重试</button></div>
            </section>
          </template>
          <template v-else>
            <span class="sr-only" role="status">正在加载首页…</span>
            <div class="sk sk-hello"></div>
            <div class="sk sk-chip"></div>
            <div class="sk sk-hero"></div>
            <div class="sk sk-sec"></div>
            <div class="sk sk-quick">
              <i></i><i></i><i></i>
            </div>
            <div class="sk sk-row"></div>
            <div class="sk sk-row"></div>
          </template>
        </div>

        <KeepAlive v-else>
          <FavoriteList
            v-if="tab === 'home' && subview === 'favorites'"
            :volume="volumeState"
            :favorite-ids="favoriteIds"
            @toggle-favorite="toggleFavorite"
            @notify="showToast"
            @changed="refreshLearning"
            @back="subview = null"
            @open-volume-sheet="openVolumeSheet"
          />
          <MembershipView
            v-else-if="subview === 'membership'"
            @back="subview = null"
            @notify="showToast"
          />
          <AccountView
            v-else-if="subview === 'account'"
            @back="subview = null"
            @open-doc="(t: string) => openLegal(t, 'account')"
            @notify="showToast"
          />
          <ReportView
            v-else-if="subview === 'report'"
            :term="currentTerm"
            :grade="currentGrade"
            :volume-label="currentVolumeLabel"
            @back="subview = null"
            @start="closeReportAndPractice"
          />
          <HomeView
            v-else-if="tab === 'home' && home"
            :user="user"
            :home="home"
            :mistake-count="mistakeCount"
            @start="openPractice"
            @resume="resumeSession"
            @open-mistakes="tab = 'mistakes'"
            @open-favorites="openFavorites"
            @open-notes="tab = 'notes'"
            @open-report="subview = 'report'"
            @open-membership="subview = 'membership'"
            @open-profile="tab = 'profile'"
            @switch-volume="switchVolume"
            @open-volume-sheet="openVolumeSheet"
            @edit-prefs="setupEdit = true"
            @refresh="loadHome()"
            @notify="showToast"
          />
          <PracticeView
            v-else-if="tab === 'practice'"
            :meta="meta"
            :preset="practicePreset"
            :home="home"
            @started="onSessionStarted"
            @refresh="loadHome(true)"
            @open-volume-sheet="openVolumeSheet"
          />
          <MistakeBook
            v-else-if="tab === 'mistakes'"
            :volume="volumeState"
            :favorite-ids="favoriteIds"
            @toggle-favorite="toggleFavorite"
            @notify="showToast"
            @changed="refreshLearning"
            @open-volume-sheet="openVolumeSheet"
          />
          <NotesView v-else-if="tab === 'notes'" :volume="volumeState" @open-volume-sheet="openVolumeSheet" @notify="showToast" />
          <ProfileView
            v-else
            :user="user"
            @updated="onUserUpdated"
            @logout="doLogout"
            @notify="showToast"
            @open-membership="subview = 'membership'"
            @open-account="subview = 'account'"
            @open-report="subview = 'report'"
            @open-doc="(t: string) => openLegal(t, 'profile')"
          />
        </KeepAlive>
      </main>

      <!-- 六册矩阵面板（P4-A）：首页 VolBar / 速记册别胶囊等入口共用 -->
      <VolumeSheet
        :open="volSheetOpen"
        :current="home?.prefs ? { grade: home.prefs.grade, term: home.prefs.term } : null"
        :volumes="home?.volumes ?? []"
        :busy="volBusy"
        @close="volSheetOpen = false"
        @enter="switchVolume"
        @edit-prefs="editPrefsFromSheet"
        @notify="showToast"
      />

      <nav v-if="!immersive" class="tabbar" aria-label="主导航">
        <button
          v-for="t in tabItems"
          :key="t.key"
          class="tab"
          :class="{ active: tab === t.key }"
          :aria-current="tab === t.key ? 'page' : undefined"
          @click="tab = t.key"
        >
          <span class="tab-ico" aria-hidden="true">
            <svg viewBox="0 0 24 24"><path v-for="(d, i) in iconPaths[t.key]" :key="i" :d="d" /></svg>
          </span>
          <span class="tab-label">{{ t.label }}</span>
        </button>
      </nav>
    </template>

    <!-- 放在最外层：未登录时（如会话过期被退回登录页）也能看到提示 -->
    <Transition name="toast">
      <div v-if="toastText" class="toast" role="status">{{ toastText }}</div>
    </Transition>
  </div>
</template>

<style scoped>
.app {
  max-width: 560px;
  margin: 0 auto;
  min-height: 100dvh;
  padding-bottom: calc(var(--tabbar-h) + env(safe-area-inset-bottom, 0px) + 22px);
  background: var(--page);
  box-shadow: 0 0 0 1px rgba(18, 51, 44, 0.05), 0 30px 80px -40px rgba(18, 51, 44, 0.35);
}
.app.guest { padding-bottom: 0; }
.app.immersive { padding-bottom: env(safe-area-inset-bottom, 0px); }
.boot {
  min-height: 100dvh;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  color: var(--muted);
  font-size: 14.5px;
}
.top { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 18px 18px 12px; }
.brand { display: flex; align-items: center; gap: 11px; }
.mark {
  position: relative;
  width: 38px;
  height: 38px;
  flex: none;
  border-radius: 50%;
  background: radial-gradient(circle at 34% 30%, #ffc56b, #ff9a1f 72%);
  transform: rotate(-8deg);
  box-shadow: 0 6px 14px -8px rgba(238, 134, 20, 0.85);
}
.mark::after {
  content: "";
  position: absolute;
  top: -5px;
  right: 3px;
  width: 16px;
  height: 10px;
  background: linear-gradient(135deg, #2aa06c, #167a52);
  border-radius: 100% 0 100% 0;
  transform: rotate(12deg);
}
.brand-text h1 { font-size: 20px; font-weight: 800; line-height: 1.2; letter-spacing: 0.3px; }
.brand-text p { font-size: 12.5px; color: var(--muted); margin-top: 1px; }
.badge { flex: none; font-size: 12px; font-weight: 700; color: #9a5a08; background: var(--orange-100); padding: 4px 10px; border-radius: 999px; }
.stage { padding: 4px 16px 0; }

/* ---------- 错题重练回放的顶部返回条 ---------- */
.replay-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 8px 0 10px; }
.back { min-height: 44px; padding: 0 10px 0 4px; border-radius: 10px; font-size: 14.5px; font-weight: 700; color: var(--green-800); }
.back:hover { background: var(--green-50); }
.tag { display: inline-flex; align-items: center; min-height: 26px; padding: 2px 10px; border-radius: 8px; font-size: 12px; font-weight: 700; white-space: nowrap; }
.tag.warm { background: var(--orange-100); color: #8a5408; }

/* ---------- 首页骨架屏 ---------- */
.home-loading { display: flex; flex-direction: column; gap: 10px; padding-top: 6px; }
.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
.sk { border-radius: 16px; background: linear-gradient(100deg, #e9f0ec 20%, #f4f8f6 40%, #e9f0ec 60%); background-size: 220% 100%; animation: sk-shine 1.3s linear infinite; }
.sk-hello { height: 46px; width: 72%; border-radius: 12px; }
.sk-chip { height: 32px; width: 46%; border-radius: 999px; }
.sk-hero { height: 168px; border-radius: 22px; }
.sk-sec { height: 20px; width: 38%; margin-top: 8px; border-radius: 8px; }
.sk-quick { display: grid; grid-template-columns: repeat(3, 1fr); gap: 9px; background: none; animation: none; height: auto; }
.sk-quick i { display: block; height: 92px; border-radius: 16px; background: linear-gradient(100deg, #e9f0ec 20%, #f4f8f6 40%, #e9f0ec 60%); background-size: 220% 100%; animation: sk-shine 1.3s linear infinite; }
.sk-row { height: 64px; }
@keyframes sk-shine { from { background-position: 120% 0; } to { background-position: -100% 0; } }
@media (prefers-reduced-motion: reduce) {
  .sk, .sk-quick i { animation: none; }
}

.tabbar {
  position: fixed;
  left: 50%;
  bottom: 0;
  transform: translateX(-50%);
  width: 100%;
  max-width: 560px;
  height: calc(var(--tabbar-h) + env(safe-area-inset-bottom, 0px));
  padding-bottom: env(safe-area-inset-bottom, 0px);
  display: grid;
  grid-template-columns: repeat(5, 1fr);
  background: rgba(255, 255, 255, 0.94);
  backdrop-filter: blur(14px);
  -webkit-backdrop-filter: blur(14px);
  border-top: 1px solid var(--line);
  z-index: 20;
}
.tab { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 2px; font-size: 11.5px; font-weight: 600; color: var(--muted); transition: color 0.16s; }
.tab-ico { width: 40px; height: 28px; border-radius: 999px; display: grid; place-items: center; transition: background 0.18s; }
.tab svg { width: 22px; height: 22px; fill: none; stroke: currentColor; stroke-width: 1.8; stroke-linecap: round; stroke-linejoin: round; }
.tab.active { color: var(--green-800); }
.tab.active .tab-ico { background: var(--green-50); }
.tab.active .tab-ico svg { stroke: var(--green-700); }

.toast {
  position: fixed;
  left: 50%;
  transform: translateX(-50%);
  bottom: calc(var(--tabbar-h) + env(safe-area-inset-bottom, 0px) + 20px);
  background: rgba(18, 51, 44, 0.92);
  color: #fff;
  font-size: 14px;
  font-weight: 500;
  padding: 10px 16px;
  border-radius: 999px;
  z-index: 40;
  max-width: 86vw;
  text-align: center;
  box-shadow: var(--shadow-pop);
}
.app.immersive .toast {
  top: calc(env(safe-area-inset-top, 0px) + 16px);
  bottom: auto;
}
.toast-enter-active, .toast-leave-active { transition: opacity 0.18s ease, transform 0.18s ease; }
.toast-enter-from, .toast-leave-to { opacity: 0; transform: translate(-50%, 8px); }
</style>
