<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { HomeData, MetaResponse, User } from '../api'
import GradeSelect from './GradeSelect.vue'

const props = defineProps<{
  user: User
  /** GET /api/home 的只读汇总（读取不会创建会话） */
  home: HomeData
  /** /api/meta：用于各学科知识点个数（与首页统计同源） */
  meta: MetaResponse | null
  /** 各年级+学科的错题数，key = grade + '|' + subject；null 表示尚未加载 */
  mistakesBySubject: Record<string, number> | null
}>()

const emit = defineEmits<{
  (e: 'start', payload: { grade: number; subject: string; topic: string; count?: number }): void
  (e: 'resume', sessionId: string): void
  (e: 'open-mistakes'): void
  (e: 'open-favorites'): void
  (e: 'open-notes'): void
  (e: 'edit-prefs'): void
  (e: 'refresh'): void
}>()

const GRADE_NAME: Record<number, string> = { 7: '七年级', 8: '八年级', 9: '九年级' }

const hour = new Date().getHours()
const greeting = hour < 5 ? '晚上好' : hour < 9 ? '早上好' : hour < 12 ? '上午好' : hour < 18 ? '下午好' : '晚上好'
const now = new Date()
const dateText = now.getMonth() + 1 + ' 月 ' + now.getDate() + ' 日 周' + '日一二三四五六'[now.getDay()]

const catalog = computed(() => props.home.catalog)
const grades = computed(() => catalog.value.grades.filter((g) => g.subjects.length > 0))
const prefs = computed(() => props.home.prefs)
const suggestion = computed(() => props.home.suggestion)
const active = computed(() => props.home.activeSession)
const overview = computed(() => props.home.overview)
const hasRecords = computed(() => props.home.hasRecords)

const prefsText = computed(() => (prefs.value ? GRADE_NAME[prefs.value.grade] + ' · ' + prefs.value.subject : ''))
const prefsLabel = computed(() => (hasRecords.value ? '当前偏好' : '我的起点'))

// ---------- 选科练习：年级下拉 + 当前年级的学科列表（全部来自动态统计）
const grade = ref<number>(prefs.value?.grade ?? (grades.value.find((g) => g.grade === 7) ?? grades.value[0])?.grade ?? 7)
watch(
  () => [prefs.value?.grade, grades.value.length] as const,
  () => {
    if (prefs.value && grades.value.some((g) => g.grade === prefs.value!.grade)) grade.value = prefs.value.grade
    if (grades.value.length && !grades.value.some((g) => g.grade === grade.value)) {
      grade.value = (grades.value.find((g) => g.grade === 7) ?? grades.value[0]).grade
    }
  },
)
const currentGrade = computed(() => grades.value.find((g) => g.grade === grade.value) ?? null)
const gradeLabel = (g: number) => GRADE_NAME[g] ?? g + '年级'

const homeAttempted = computed<((g: number) => number) | undefined>(() => {
  const map = new Map<number, number>()
  for (const s of overview.value.subjects) map.set(s.grade, (map.get(s.grade) ?? 0) + s.attempted)
  return (g: number) => map.get(g) ?? 0
})

function attemptedOf(g: number, subject: string): number {
  return overview.value.subjects.find((s) => s.grade === g && s.subject === subject)?.attempted ?? 0
}
function topicCountOf(g: number, subject: string): number | null {
  const ms = props.meta?.grades.find((x) => x.grade === g)?.subjects.find((x) => x.subject === subject)
  return ms ? ms.topics.length : null
}
function mistakeCountOf(g: number, subject: string): number | null {
  if (!props.mistakesBySubject) return null
  return props.mistakesBySubject[g + '|' + subject] ?? 0
}
function barPct(g: number, subject: string, count: number): string {
  if (count <= 0) return '0%'
  return Math.min(100, Math.round((attemptedOf(g, subject) / count) * 100)) + '%'
}
const SUBJECT_TONES = ['tone-orange', 'tone-green', 'tone-blue', 'tone-mint', 'tone-warm', 'tone-teal', 'tone-sand', 'tone-leaf']
function toneOf(subject: string): string {
  let h = 0
  for (let i = 0; i < subject.length; i++) h = (h * 31 + subject.charCodeAt(i)) >>> 0
  return SUBJECT_TONES[h % SUBJECT_TONES.length]
}
function pickSubject(subject: string) {
  if (!currentGrade.value) return
  emit('start', { grade: currentGrade.value.grade, subject, topic: '' })
}

// ---------- 老用户：今日学习
const goal = computed(() => overview.value.today.goal)
const todayAttempts = computed(() => overview.value.today.attempts)
const todayCorrect = computed(() => overview.value.today.correct)
const todayRate = computed(() => (todayAttempts.value ? Math.round((todayCorrect.value / todayAttempts.value) * 100) + '%' : '—'))
const ringRatio = computed(() => Math.min(1, todayAttempts.value / Math.max(1, goal.value)))
const ringPct = computed(() => Math.round(ringRatio.value * 100))
const RING_C = 2 * Math.PI * 27
const streakText = computed(() => {
  const n = overview.value.streakDays
  if (n > 0) return '已连续学习 ' + n + ' 天'
  return hasRecords.value ? '今天还没开始，先来一组吧' : '从第一组开始'
})
const last = computed(() => overview.value.recent[0] ?? null)
const lastText = computed(() =>
  last.value ? '上次：' + gradeLabel(last.value.grade) + last.value.subject + ' · ' + last.value.topic : '还没有练习记录',
)

/** 老用户首页主按钮：带上当前偏好进练习设置页（只预填，不直接建会话） */
function startForPrefs() {
  if (!suggestion.value) return
  emit('start', {
    grade: suggestion.value.grade,
    subject: suggestion.value.subject,
    topic: '',
    count: Math.min(10, Math.max(1, suggestion.value.available)),
  })
}

// ---------- 新用户：首次推荐练习（点击只预填设置页，不直接开始）
function tryBasics() {
  const s = suggestion.value
  if (!s || s.available < 1) return
  emit('start', { grade: s.grade, subject: s.subject, topic: '', count: s.count })
}
function customStart() {
  const s = suggestion.value
  if (!s) return
  emit('start', { grade: s.grade, subject: s.subject, topic: '' })
}

const quick = computed(() => [
  {
    key: 'mistakes',
    label: '错题重练',
    sub: overview.value.mistakeCount + ' 道待巩固',
    tone: 'ic-red',
    paths: ['M6 4.5A1.5 1.5 0 0 1 7.5 3h9A1.5 1.5 0 0 1 18 4.5V21l-6-3.5L6 21z', 'm10 9 4 4M14 9l-4 4'],
  },
  {
    key: 'favorites',
    label: '我的收藏',
    sub: overview.value.favoriteCount + ' 道题目',
    tone: 'ic-orange',
    paths: ['m12 3.5 2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.9l-5.2 2.7 1-5.8-4.3-4.1 5.9-.9z'],
  },
  {
    key: 'notes',
    label: '知识速记',
    sub: props.home.notesTotal + ' 条速记',
    tone: 'ic-green',
    paths: ['M5 4.5h9a3 3 0 0 1 3 3V21H8a3 3 0 0 1-3-3z', 'M17 7.5h2a2 2 0 0 1 2 2V21', 'M9 9.5h5M9 13h5'],
  },
])
function openQuick(key: string) {
  if (key === 'mistakes') emit('open-mistakes')
  else if (key === 'favorites') emit('open-favorites')
  else emit('open-notes')
}
</script>

<template>
  <div class="home">
    <!-- 问候栏 -->
    <div class="hello">
      <span class="mark" aria-hidden="true"></span>
      <div class="hello-text">
        <h1>{{ greeting }}，{{ user.username }}</h1>
        <p>{{ hasRecords ? '今天也要加油呀 · ' + streakText : '欢迎来到小橘练习，先确认一下你的起点' }}</p>
      </div>
      <span class="badge">测试版</span>
    </div>

    <section v-if="!grades.length" class="state">
      <div class="ico warm" aria-hidden="true">!</div>
      <h3>题库还没有上架的题目</h3>
      <p>管理员在后台审核通过并上架后，这里会自动出现可以练习的题目。</p>
      <div class="actions"><button class="btn-secondary" type="button" @click="emit('refresh')">刷新看看</button></div>
    </section>

    <template v-else>
      <!-- 当前起点 / 偏好 -->
      <div class="pref-row">
        <span class="pref-chip">
          <i>{{ prefsLabel }}</i>
          <b>{{ prefsText }}</b>
        </span>
        <button class="btn-mini" type="button" @click="emit('edit-prefs')">换一科</button>
      </div>

      <!-- ============ 新用户首页（还没有真实答题记录） ============ -->
      <template v-if="!hasRecords">
        <section v-if="suggestion" class="suggest" aria-label="首次推荐练习">
          <div class="suggest-head">
            <span class="s-ico" :class="toneOf(suggestion.subject)" aria-hidden="true">{{ suggestion.subject.slice(0, 1) }}</span>
            <div class="s-title">
              <small>首次推荐 · {{ gradeLabel(suggestion.grade) }}</small>
              <b>{{ suggestion.subject }}入门练习</b>
            </div>
            <span class="s-avail">{{ suggestion.available }} 题可练</span>
          </div>
          <p class="s-desc">
            共 {{ suggestion.topicCount }} 个知识点。先做 {{ suggestion.count }} 道基础题找找感觉，每题提交后立刻能看到解析和速记。
          </p>
          <button class="btn-primary s-btn" type="button" @click="tryBasics">
            {{ suggestion.count }} 道基础题体验 · 去设置 →
          </button>
          <button class="btn-link" type="button" @click="customStart">自选知识点和题量 →</button>
        </section>
        <section v-else class="state" aria-label="首次推荐练习">
          <div class="ico warm" aria-hidden="true">!</div>
          <h3>首选学科暂时没有可用题目</h3>
          <p>可以点上方「换一科」，选一个还有题目的学科。</p>
        </section>

        <template v-if="suggestion && suggestion.note">
          <div class="sec-head">
            <h2>知识点速记</h2>
            <span>同科速记 · 来自速记本</span>
          </div>
          <section class="note-card" aria-label="知识点速记">
            <div class="note-top">
              <span class="note-topic">{{ suggestion.note.topic }}</span>
              <span class="note-cnt">共 {{ suggestion.note.count }} 题用到</span>
            </div>
            <p>{{ suggestion.note.note }}</p>
            <button class="btn-link left" type="button" @click="emit('open-notes')">查看全部 {{ home.notesTotal }} 条速记 →</button>
          </section>
        </template>

        <div class="sec-head">
          <h2>学习引导</h2>
          <span>三步开始</span>
        </div>
        <ol class="guide" aria-label="学习引导">
          <li><span class="g-num">1</span><div><b>选年级和学科</b><p>在下面「学科选择」里挑一个想练的学科，直接进入练习设置。</p></div></li>
          <li><span class="g-num">2</span><div><b>定知识点和题量</b><p>可以只练某个知识点，也可以 5 题、10 题或自定义题量；点「开始练习」才会开始计时计题。</p></div></li>
          <li><span class="g-num">3</span><div><b>看解析、收错题</b><p>每题提交后立刻判分并给出解析；答错的题自动进错题本，答对就移出。</p></div></li>
        </ol>
      </template>

      <!-- ============ 老用户首页（有真实学习记录） ============ -->
      <template v-else>
        <!-- 有未完成练习：优先继续 -->
        <section v-if="active" class="resume" aria-label="继续上次练习">
          <div class="resume-top">
            <span class="r-pill">未完成练习</span>
            <span class="r-order">{{ active.order === 'random' ? '随机出题' : '按顺序出题' }}</span>
          </div>
          <h2 class="r-title">{{ gradeLabel(active.grade) }}{{ active.subject }}</h2>
          <p class="r-topics">
            <span>知识点</span>
            {{ active.topics.length ? active.topics.join('、') : '全部知识点' }}
          </p>
          <div class="r-bar" role="img" :aria-label="'已完成 ' + active.answered + ' 题，共 ' + active.total + ' 题'">
            <i :style="{ width: (active.total ? Math.round((active.answered / active.total) * 100) : 0) + '%' }"></i>
          </div>
          <p class="r-progress">
            已完成 <b>{{ active.answered }}</b> / {{ active.total }} 题，还剩 <b>{{ active.remaining }}</b> 题
            <template v-if="active.currentSeq"> · 下一题第 {{ active.currentSeq }} 题</template>
          </p>
          <div class="resume-foot">
            <p>接着上次的进度做，已提交的题不会重复计分。</p>
            <button class="btn-light" type="button" @click="emit('resume', active.id)">
              继续练习
              <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6" /></svg>
            </button>
          </div>
        </section>

        <!-- 没有未完成练习：今日学习 -->
        <section v-else class="today" aria-label="今日学习">
          <div class="today-top">
            <span>今日目标 · <b>{{ goal }} 题</b></span>
            <span>{{ dateText }}</span>
          </div>
          <div class="today-mid">
            <div>
              <div class="today-num">
                <b>{{ todayAttempts }}</b>
                <span>/ {{ goal }} 题</span>
              </div>
              <div class="today-meta">今日正确率 <b>{{ todayRate }}</b> · 答对 {{ todayCorrect }} 题 · 还有 {{ Math.max(0, goal - todayAttempts) }} 题达标</div>
            </div>
            <div class="ring" role="img" :aria-label="'今日目标完成 ' + ringPct + '%'">
              <svg width="68" height="68" viewBox="0 0 68 68" aria-hidden="true">
                <circle cx="34" cy="34" r="27" fill="none" stroke="rgba(255,255,255,.18)" stroke-width="7" />
                <circle
                  cx="34" cy="34" r="27" fill="none" stroke="#ffb04a" stroke-width="7" stroke-linecap="round"
                  :stroke-dasharray="(RING_C * ringRatio).toFixed(1) + ' ' + RING_C.toFixed(1)"
                />
              </svg>
              <span>{{ ringPct }}%</span>
            </div>
          </div>
          <div class="today-bottom">
            <p>{{ lastText }} · {{ streakText }}</p>
            <button v-if="suggestion" class="btn-light" type="button" @click="startForPrefs">
              开始练习
              <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6" /></svg>
            </button>
          </div>
        </section>

        <!-- 待巩固错题提示 + 快速复习三卡 -->
        <div class="sec-head quick-head">
          <h2>快速复习</h2>
          <span>还有 {{ overview.mistakeCount }} 道错题待巩固</span>
        </div>
        <div class="quick">
          <button v-for="q in quick" :key="q.key" class="q" type="button" @click="openQuick(q.key)">
            <span class="ico" :class="q.tone" aria-hidden="true">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path v-for="(d, i) in q.paths" :key="i" :d="d" /></svg>
            </span>
            <b>{{ q.label }}</b>
            <small>{{ q.sub }}</small>
          </button>
        </div>
      </template>

      <!-- ============ 学科选择 / 选科练习（新老用户共用，动态统计） ============ -->
      <div class="sec-head">
        <h2>{{ hasRecords ? '选科练习' : '学科选择' }}</h2>
        <span>全部年级 {{ catalog.subjectCount }} 个学科 · {{ catalog.totalPublished }} 题</span>
      </div>
      <GradeSelect :model-value="grade" :grades="grades" :attempted="homeAttempted" @update:model-value="grade = $event" />
      <p v-if="currentGrade" class="grade-line">
        {{ gradeLabel(currentGrade.grade) }}：{{ currentGrade.subjectCount }} 个学科 · {{ currentGrade.questionCount }} 道题
      </p>

      <div class="subj-list">
        <button
          v-for="s in currentGrade?.subjects ?? []"
          :key="s.subject"
          class="subj-row"
          type="button"
          :aria-label="'练习' + gradeLabel(grade) + s.subject + '，共 ' + s.count + ' 题'"
          @click="pickSubject(s.subject)"
        >
          <span class="subj-ico" :class="toneOf(s.subject)" aria-hidden="true">{{ s.subject.slice(0, 1) }}</span>
          <span class="subj-body">
            <span class="subj-top">
              <b>{{ s.subject }}</b>
              <span class="subj-cnt">{{ s.count }} 题</span>
            </span>
            <span class="subj-sub">
              {{ topicCountOf(grade, s.subject) ?? '—' }} 个知识点 · 已练 {{ attemptedOf(grade, s.subject) }} 题<template v-if="(mistakeCountOf(grade, s.subject) ?? 0) > 0"> · 错题 {{ mistakeCountOf(grade, s.subject) }} 道</template>
            </span>
            <span v-if="attemptedOf(grade, s.subject) > 0" class="s-bar" aria-hidden="true">
              <i :style="{ width: barPct(grade, s.subject, s.count) }"></i>
            </span>
          </span>
          <span class="chev" aria-hidden="true">›</span>
        </button>
      </div>
    </template>
  </div>
</template>

<style scoped>
.home { display: block; }

.hello { display: flex; align-items: center; gap: 10px; padding: 4px 2px 10px; }
.mark {
  position: relative; width: 40px; height: 40px; flex: none; border-radius: 50%;
  background: radial-gradient(circle at 34% 30%, #ffc56b, #ff9a1f 72%);
  box-shadow: 0 6px 14px -8px rgba(238, 134, 20, 0.85);
}
.mark::after {
  content: ""; position: absolute; top: -4px; right: 3px; width: 17px; height: 10px;
  border-radius: 100% 0 100% 0; background: linear-gradient(135deg, #2aa06c, #167a52); transform: rotate(12deg);
}
.hello-text { flex: 1; min-width: 0; }
.hello h1 { font-size: 16.5px; font-weight: 800; line-height: 1.35; color: #142F30; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.hello p { font-size: 12px; color: var(--muted); margin-top: 1px; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.badge { flex: none; font-size: 12px; font-weight: 700; color: #9a5a08; background: var(--orange-100); padding: 4px 10px; border-radius: 999px; }

.pref-row { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 10px; }
.pref-chip { display: inline-flex; align-items: center; gap: 7px; min-height: 32px; padding: 2px 4px 2px 10px; border-radius: 999px; background: #fff; border: 1px solid var(--line); }
.pref-chip i { font-style: normal; font-size: 11.5px; color: var(--muted); }
.pref-chip b { font-size: 12.5px; font-weight: 800; color: #006C58; padding-right: 6px; }
.btn-mini { min-height: 36px; padding: 0 12px; border-radius: 999px; background: #D6F2E5; color: #085a45; font-size: 12.5px; font-weight: 800; flex: none; }
.btn-mini:active { transform: scale(0.97); }

.sec-head { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; margin: 18px 2px 9px; }
.sec-head h2 { font-size: 16px; font-weight: 800; color: #142F30; }
.sec-head span { font-size: 12px; color: var(--muted); font-variant-numeric: tabular-nums; text-align: right; }
.quick-head { margin-top: 16px; }

/* ---------- 新用户 ---------- */
.suggest { background: #fff; border: 1px solid var(--line); border-radius: 22px; padding: 15px 15px 14px; box-shadow: 0 14px 30px -24px rgba(18, 51, 44, 0.5); }
.suggest-head { display: flex; align-items: center; gap: 11px; }
.s-ico { width: 44px; height: 44px; border-radius: 14px; flex: none; display: grid; place-items: center; font-size: 19px; font-weight: 800; color: #fff; }
.s-title { flex: 1; min-width: 0; }
.s-title small { display: block; font-size: 11.5px; font-weight: 700; color: #00795f; }
.s-title b { display: block; font-size: 17px; font-weight: 800; color: #142F30; line-height: 1.35; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.s-avail { flex: none; font-size: 12px; font-weight: 800; color: #085a45; background: #D6F2E5; padding: 4px 10px; border-radius: 999px; font-variant-numeric: tabular-nums; white-space: nowrap; }
.s-desc { margin-top: 10px; font-size: 13px; line-height: 1.65; color: #3d5750; }
.s-btn { margin-top: 12px; }
.btn-link { display: block; width: 100%; min-height: 44px; padding: 8px 4px 4px; font-size: 13.5px; font-weight: 700; color: #006C58; text-align: center; }
.btn-link.left { text-align: left; padding-left: 0; min-height: 38px; }
.btn-link:hover { text-decoration: underline; }

.note-card { background: #fff; border: 1px solid var(--line); border-radius: 18px; padding: 13px 14px 10px; }
.note-top { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.note-topic { display: inline-flex; align-items: center; min-height: 26px; padding: 2px 10px; border-radius: 8px; background: #D6F2E5; color: #085a45; font-size: 12.5px; font-weight: 800; }
.note-cnt { font-size: 11.5px; color: var(--muted); font-variant-numeric: tabular-nums; }
.note-card p { margin-top: 9px; font-size: 14.5px; line-height: 1.7; color: #142F30; overflow-wrap: anywhere; }

.guide { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.guide li { display: flex; gap: 10px; align-items: flex-start; padding: 11px 13px; border-radius: 16px; background: #fff; border: 1px solid var(--line); }
.g-num { width: 26px; height: 26px; flex: none; border-radius: 50%; display: grid; place-items: center; background: #D6F2E5; color: #006C58; font-size: 13px; font-weight: 800; }
.guide b { display: block; font-size: 14.5px; font-weight: 800; color: #142F30; line-height: 1.4; }
.guide p { margin-top: 2px; font-size: 12.5px; line-height: 1.6; color: var(--muted); }

/* ---------- 老用户 ---------- */
.resume {
  position: relative; border-radius: 22px; padding: 15px 16px 14px; color: #fff; overflow: hidden;
  background: linear-gradient(135deg, #0c8468 0%, #07604f 62%, #064b3f 100%);
  box-shadow: 0 16px 30px -18px rgba(6, 90, 73, 0.75);
}
.resume::before { content: ""; position: absolute; right: -40px; top: -56px; width: 170px; height: 170px; border-radius: 50%; background: rgba(255, 255, 255, 0.07); }
.resume-top { position: relative; z-index: 1; display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.r-pill { font-size: 12px; font-weight: 800; color: #064b3f; background: #ffd08a; padding: 3px 10px; border-radius: 999px; }
.r-order { font-size: 12px; color: rgba(255, 255, 255, 0.8); }
.r-title { position: relative; z-index: 1; margin-top: 10px; font-size: 21px; font-weight: 800; line-height: 1.3; }
.r-topics { position: relative; z-index: 1; margin-top: 4px; font-size: 13px; line-height: 1.6; color: rgba(255, 255, 255, 0.9); overflow-wrap: anywhere; }
.r-topics span { display: inline-block; margin-right: 6px; padding: 0 7px; border-radius: 6px; background: rgba(255, 255, 255, 0.16); font-size: 11.5px; font-weight: 700; }
.r-bar { position: relative; z-index: 1; height: 8px; margin-top: 12px; border-radius: 99px; background: rgba(255, 255, 255, 0.2); overflow: hidden; }
.r-bar i { display: block; height: 100%; border-radius: 99px; background: #FFAB43; transition: width 0.3s ease; }
.r-progress { position: relative; z-index: 1; margin-top: 8px; font-size: 13px; color: rgba(255, 255, 255, 0.88); font-variant-numeric: tabular-nums; }
.r-progress b { color: #ffd08a; font-weight: 800; font-size: 15px; }
.resume-foot { position: relative; z-index: 1; display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-top: 12px; padding-top: 11px; border-top: 1px solid rgba(255, 255, 255, 0.14); }
.resume-foot p { min-width: 0; font-size: 12px; line-height: 1.45; color: rgba(255, 255, 255, 0.8); }

.today {
  position: relative; border-radius: 22px; padding: 16px 16px 14px; color: #fff; overflow: hidden;
  background: linear-gradient(135deg, #0c8468 0%, #07604f 62%, #064b3f 100%);
  box-shadow: 0 16px 30px -18px rgba(6, 90, 73, 0.75);
}
.today::before { content: ""; position: absolute; right: -40px; top: -56px; width: 170px; height: 170px; border-radius: 50%; background: rgba(255, 255, 255, 0.07); }
.today::after { content: ""; position: absolute; right: 36px; bottom: -70px; width: 120px; height: 120px; border-radius: 50%; background: rgba(255, 157, 46, 0.16); }
.today-top { position: relative; z-index: 1; display: flex; align-items: center; justify-content: space-between; font-size: 12.5px; color: rgba(255, 255, 255, 0.82); }
.today-top b { font-weight: 700; color: #fff; letter-spacing: 0.3px; }
.today-mid { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-top: 8px; position: relative; z-index: 1; }
.today-num { display: flex; align-items: baseline; gap: 6px; }
.today-num b { font-size: 36px; font-weight: 800; line-height: 1.1; font-variant-numeric: tabular-nums; letter-spacing: -0.5px; }
.today-num span { font-size: 13px; color: rgba(255, 255, 255, 0.78); }
.today-meta { margin-top: 5px; font-size: 12px; line-height: 1.5; color: rgba(255, 255, 255, 0.82); font-variant-numeric: tabular-nums; }
.today-meta b { color: #ffd08a; font-weight: 700; }
.ring { position: relative; width: 68px; height: 68px; flex: none; }
.ring svg { display: block; transform: rotate(-90deg); }
.ring span { position: absolute; inset: 0; display: grid; place-items: center; font-size: 13px; font-weight: 800; color: #ffd08a; font-variant-numeric: tabular-nums; }
.today-bottom { position: relative; z-index: 1; display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-top: 12px; padding-top: 11px; border-top: 1px solid rgba(255, 255, 255, 0.14); }
.today-bottom p { min-width: 0; font-size: 12px; color: rgba(255, 255, 255, 0.82); line-height: 1.45; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.btn-light { flex: none; min-height: 40px; padding: 0 15px; border-radius: 999px; background: #fff; color: #006C58; font-size: 13.5px; font-weight: 800; display: inline-flex; align-items: center; gap: 4px; box-shadow: 0 8px 16px -10px rgba(0, 0, 0, 0.4); }
.btn-light:active { transform: scale(0.97); }

.quick { display: grid; grid-template-columns: repeat(3, 1fr); gap: 9px; }
.q { background: #fff; border: 1px solid var(--line); border-radius: 16px; padding: 11px 6px 10px; text-align: center; transition: transform 0.12s, border-color 0.16s; min-height: 92px; }
.q:active { transform: scale(0.97); }
.q .ico { width: 34px; height: 34px; border-radius: 11px; margin: 0 auto 6px; display: grid; place-items: center; }
.q b { display: block; font-size: 12.5px; font-weight: 800; color: #142F30; }
.q small { display: block; font-size: 11px; color: var(--muted); margin-top: 1px; font-variant-numeric: tabular-nums; }
.ic-red { background: var(--red-50); color: var(--red-600); }
.ic-orange { background: var(--orange-100); color: #c66f0b; }
.ic-green { background: #D6F2E5; color: #006C58; }

/* ---------- 学科列表 ---------- */
.grade-line { margin: 8px 2px 0; font-size: 12px; color: var(--muted); font-variant-numeric: tabular-nums; }
.subj-list { display: flex; flex-direction: column; gap: 8px; margin-top: 10px; }
.subj-row {
  display: flex; align-items: center; gap: 11px; width: 100%; min-height: 64px; text-align: left;
  background: #fff; border: 1px solid var(--line); border-radius: 16px; padding: 10px 12px;
  transition: transform 0.12s, border-color 0.16s, box-shadow 0.16s;
}
.subj-row:hover { border-color: #b9d8cd; }
.subj-row:active { transform: scale(0.99); }
.subj-ico { width: 40px; height: 40px; border-radius: 13px; flex: none; display: grid; place-items: center; font-size: 17px; font-weight: 800; color: #fff; }
.subj-body { flex: 1; min-width: 0; display: block; }
.subj-top { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; }
.subj-top b { font-size: 15px; font-weight: 800; color: #142F30; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.subj-cnt { flex: none; font-size: 12.5px; font-weight: 700; color: #006C58; font-variant-numeric: tabular-nums; }
.subj-sub { display: block; margin-top: 1px; font-size: 12px; color: var(--muted); font-variant-numeric: tabular-nums; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.s-bar { display: block; height: 4px; border-radius: 99px; background: #e9f0ec; margin-top: 6px; overflow: hidden; }
.s-bar i { display: block; height: 100%; border-radius: 99px; background: linear-gradient(90deg, #0a8f74, #38b894); }
.chev { color: #9db0aa; font-size: 19px; flex: none; line-height: 1; }

.tone-orange { background: linear-gradient(140deg, #ffb04a, #ee8614); }
.tone-green { background: linear-gradient(140deg, #12a583, #006C58); }
.tone-blue { background: linear-gradient(140deg, #5b8de0, #386BC2); }
.tone-mint { background: linear-gradient(140deg, #3dbfa0, #0a8f74); }
.tone-warm { background: linear-gradient(140deg, #f08a6a, #CA5036); }
.tone-teal { background: linear-gradient(140deg, #2f9aa8, #0f6c78); }
.tone-sand { background: linear-gradient(140deg, #d9a441, #b0761a); }
.tone-leaf { background: linear-gradient(140deg, #6bb06b, #3d8a3d); }
</style>
