<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import * as api from './api'
import type { MetaResponse, Overview, PublicQuestion, Stats, User } from './api'
import HomeView from './components/HomeView.vue'
import PracticeView from './components/PracticeView.vue'
import MistakeBook from './components/MistakeBook.vue'
import FavoriteList from './components/FavoriteList.vue'
import NotesView from './components/NotesView.vue'
import LoginView from './components/LoginView.vue'
import ProfileView from './components/ProfileView.vue'

type Tab = 'home' | 'practice' | 'mistakes' | 'notes' | 'profile'

interface PracticePreset {
  grade: number
  subject: string
  topic: string
  nonce: number
}

const tab = ref<Tab>('home')
/** 首页快捷入口进入的收藏子视图（不占底部导航位置） */
const subview = ref<'favorites' | null>(null)
/** 当前登录用户；null 表示未登录（只显示登录页，不渲染主界面和 KeepAlive 缓存） */
const user = ref<User | null>(null)
const authChecked = ref(false)
const meta = ref<MetaResponse | null>(null)
const metaError = ref('')
const favoriteIds = ref<string[]>([])
const stats = ref<Stats | null>(null)
const overview = ref<Overview | null>(null)
const overviewError = ref('')
const overviewLoading = ref(false)
const notesTotal = ref<number | null>(null)
const practicePreset = ref<PracticePreset | null>(null)
let presetNonce = 0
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

/** 首页 / 练习页自带页面头与测试版徽标；其余页面沿用全局品牌头 */
const showTop = computed(() => tab.value === 'mistakes' || tab.value === 'notes' || tab.value === 'profile')

function showToast(text: string, ms = 2200) {
  toastText.value = text
  if (toastTimer) clearTimeout(toastTimer)
  toastTimer = setTimeout(() => (toastText.value = ''), ms)
}

async function refreshMeta(silent = true) {
  try {
    meta.value = await api.getMeta()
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

async function refreshStats() {
  try {
    stats.value = await api.getStats()
  } catch {
    /* 统计非关键路径，失败不打断 */
  }
}

async function refreshOverview() {
  if (!user.value) return
  overviewLoading.value = true
  try {
    overview.value = await api.getOverview()
    overviewError.value = ''
  } catch (e) {
    overviewError.value = (e as Error).message || '加载失败'
  } finally {
    overviewLoading.value = false
  }
}

async function refreshNotesTotal() {
  try {
    const r = await api.getNotes()
    notesTotal.value = r.total
  } catch {
    /* 速记条数非关键路径，失败时首页显示「—」 */
  }
}

async function refreshAll() {
  await Promise.all([refreshMeta(), refreshFavorites(), refreshStats(), refreshOverview(), refreshNotesTotal()])
}

/** 答题 / 移出错题 / 收藏变化后静默刷新学习数据（不打断当前界面） */
function refreshLearning() {
  refreshOverview()
  refreshStats()
}

/** 首页「继续练习」或学科卡：带上预选跳去练习页 */
function openPractice(p: { grade: number; subject: string; topic: string }) {
  practicePreset.value = { grade: p.grade, subject: p.subject, topic: p.topic, nonce: ++presetNonce }
  subview.value = null
  tab.value = 'practice'
}

function openFavorites() {
  subview.value = 'favorites'
  refreshFavorites()
  refreshOverview()
}

/** 清空上一个登录用户的界面数据（登出 / 换账号时调用） */
function resetSession() {
  meta.value = null
  metaError.value = ''
  favoriteIds.value = []
  stats.value = null
  overview.value = null
  overviewError.value = ''
  overviewLoading.value = false
  notesTotal.value = null
  practicePreset.value = null
  subview.value = null
  tab.value = 'home'
  // 清掉上一条提示，避免退出后重新登录时又弹出上一个账号的提示
  if (toastTimer) clearTimeout(toastTimer)
  toastText.value = ''
}

function onAuthed(u: User, isNew: boolean) {
  resetSession()
  user.value = u
  if (isNew) showToast('已创建账号，用户名 ' + u.username + '，可在「我的」里修改')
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
  if (u) refreshAll()
})

watch(tab, (t) => {
  if (!user.value) return
  subview.value = null
  if (t === 'home') {
    refreshMeta()
    refreshOverview()
    refreshNotesTotal()
  } else if (t === 'practice') {
    refreshMeta()
    refreshStats()
    refreshOverview()
  } else if (t === 'mistakes' || t === 'notes') {
    refreshMeta()
    refreshStats()
  }
})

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
  <div class="app" :class="{ guest: !user }">
    <div v-if="!authChecked" class="boot" role="status">
      <span class="spinner" aria-hidden="true"></span>
      {{ bootText }}
    </div>

    <LoginView v-else-if="!user" @authed="onAuthed" />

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
        <section v-if="metaError && !meta" class="state">
          <div class="ico warm" aria-hidden="true">!</div>
          <h3>题库加载失败</h3>
          <p>{{ metaError }}</p>
          <div class="actions"><button class="btn-secondary" @click="refreshAll">重试</button></div>
        </section>

        <KeepAlive v-else>
          <FavoriteList
            v-if="tab === 'home' && subview === 'favorites'"
            :favorite-ids="favoriteIds"
            @toggle-favorite="toggleFavorite"
            @notify="showToast"
            @changed="refreshLearning"
            @back="subview = null"
          />
          <HomeView
            v-else-if="tab === 'home'"
            :user="user"
            :meta="meta"
            :overview="overview"
            :overview-error="overviewError"
            :overview-loading="overviewLoading"
            :notes-total="notesTotal"
            @start="openPractice"
            @open-mistakes="tab = 'mistakes'"
            @open-favorites="openFavorites"
            @open-notes="tab = 'notes'"
            @retry-overview="refreshOverview"
            @refresh-meta="refreshAll"
          />
          <PracticeView
            v-else-if="tab === 'practice'"
            :meta="meta"
            :favorite-ids="favoriteIds"
            :stats="stats"
            :overview="overview"
            :preset="practicePreset"
            @toggle-favorite="toggleFavorite"
            @refresh="refreshAll"
            @activity="refreshLearning"
          />
          <MistakeBook
            v-else-if="tab === 'mistakes'"
            :meta="meta"
            :favorite-ids="favoriteIds"
            @toggle-favorite="toggleFavorite"
            @notify="showToast"
            @changed="refreshLearning"
          />
          <NotesView v-else-if="tab === 'notes'" :meta="meta" />
          <ProfileView
            v-else
            :user="user"
            @updated="onUserUpdated"
            @logout="doLogout"
            @notify="showToast"
          />
        </KeepAlive>
      </main>

      <nav class="tabbar" aria-label="主导航">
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
.toast-enter-active, .toast-leave-active { transition: opacity 0.18s ease, transform 0.18s ease; }
.toast-enter-from, .toast-leave-to { opacity: 0; transform: translate(-50%, 8px); }
</style>
