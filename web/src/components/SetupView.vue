<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import * as api from '../api'
import type { HomeData } from '../api'

const props = defineProps<{
  home: HomeData
  /** 修改已有偏好（从首页「换一科」进入） */
  edit?: boolean
}>()

const emit = defineEmits<{
  (e: 'saved', payload: { grade: number; subject: string }): void
  (e: 'cancel'): void
  (e: 'open-volume-sheet'): void
}>()

const GRADE_NAME: Record<number, string> = { 7: '七年级', 8: '八年级', 9: '九年级' }

// 只列出有已上架题目的年级 / 学科（来自真实题库统计，不写死）
const grades = computed(() => props.home.catalog.grades.filter((g) => g.subjects.length > 0))

function pickSubjectFor(grade: number, prefer: string): string {
  const subs = grades.value.find((g) => g.grade === grade)?.subjects ?? []
  if (subs.some((s) => s.subject === prefer)) return prefer
  return subs[0]?.subject ?? ''
}

/** 当前册别卷标（P4-A）：已保存偏好带册别；首次引导显示按月份的默认册别 */
const volShort = computed(() => {
  const p = props.home.prefs
  if (p) return api.volumeLabel(p.grade, p.term)
  return api.volumeLabel(props.home.suggested?.grade ?? 7, 'up')
})

function initialGrade(): number {
  const list = grades.value
  if (!list.length) return 7
  const want = props.edit && props.home.prefs ? props.home.prefs.grade : props.home.suggested?.grade ?? 7
  return list.some((g) => g.grade === want) ? want : (list.find((g) => g.grade === 7) ?? list[0]).grade
}

const grade = ref(initialGrade())
const subject = ref(pickSubjectFor(grade.value, (props.edit && props.home.prefs ? props.home.prefs.subject : props.home.suggested?.subject) ?? ''))
const saving = ref(false)
const errorMsg = ref('')

const current = computed(() => grades.value.find((g) => g.grade === grade.value) ?? null)
const subjects = computed(() => current.value?.subjects ?? [])
const canSave = computed(() => !!current.value && subjects.value.some((s) => s.subject === subject.value))

// 题库刷新导致当前选择失效时纠正（已保存且仍上架的偏好不会被强制改掉）
watch(
  grades,
  (list) => {
    if (!list.length) return
    if (!list.some((g) => g.grade === grade.value)) grade.value = initialGrade()
    if (!subjects.value.some((s) => s.subject === subject.value)) {
      subject.value = pickSubjectFor(grade.value, props.edit && props.home.prefs ? props.home.prefs.subject : '')
    }
  },
  { immediate: true },
)

function pickGrade(g: number) {
  if (g === grade.value) return
  grade.value = g
  // 换年级时：原学科仍存在就保留，否则回到第一个学科
  if (!subjects.value.some((s) => s.subject === subject.value)) subject.value = pickSubjectFor(g, subject.value)
  errorMsg.value = ''
}

function pickSubject(s: string) {
  subject.value = s
  errorMsg.value = ''
}

async function save() {
  if (!canSave.value || saving.value) return
  saving.value = true
  errorMsg.value = ''
  try {
    await api.putPrefs({ grade: grade.value, subject: subject.value })
    emit('saved', { grade: grade.value, subject: subject.value })
  } catch (e) {
    errorMsg.value = (e as Error).message || '保存失败，请重试'
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <div class="setup">
    <header class="brand-row">
      <div class="brand">
        <span class="mark" aria-hidden="true"></span>
        <div class="brand-text">
          <h1>小橘练习</h1>
          <p>初中四选一 · 刷题</p>
        </div>
      </div>
      <span class="badge">测试版</span>
    </header>

    <section class="hero" aria-label="学习偏好引导">
      <div class="hero-text">
        <h2>{{ edit ? '换一科，接着学' : '从哪儿开始学？' }}</h2>
        <p>{{ edit ? '选好年级和想先学的学科，首页会按新的选择推荐练习。' : '选好年级和想先学的学科，首页会按你的选择推荐练习和速记。' }}</p>
      </div>
      <button v-if="volShort" class="hero-vol" type="button" :aria-label="'当前册别 ' + volShort + '，点击切换'" @click="emit('open-volume-sheet')">
        {{ volShort }} ▾
      </button>
      <svg v-else class="hero-art" viewBox="0 0 96 96" aria-hidden="true">
        <circle cx="48" cy="48" r="44" fill="rgba(255,255,255,.55)" />
        <circle cx="46" cy="54" r="23" fill="#FFAB43" />
        <path d="M55 33c5-10 15-12 22-9-3 8-11 14-21 13z" fill="#006C58" />
        <path d="M44 42c2-4 5-7 9-8" stroke="#fff" stroke-width="3" stroke-linecap="round" fill="none" opacity=".7" />
        <path d="M28 78c9-4 31-4 40 0" stroke="#006C58" stroke-width="3" stroke-linecap="round" fill="none" opacity=".35" />
      </svg>
    </section>

    <section v-if="!grades.length" class="state">
      <div class="ico warm" aria-hidden="true">!</div>
      <h3>题库还没有上架的题目</h3>
      <p>管理员在后台审核通过并上架后，这里会出现可以选择的年级和学科。</p>
    </section>

    <template v-else>
      <h3 class="step"><span class="num">1</span>我现在读<small>只显示有已上架题目的年级</small></h3>
      <div class="grade-grid" role="group" aria-label="选择年级">
        <button
          v-for="g in grades"
          :key="g.grade"
          type="button"
          class="grade-btn"
          :class="{ on: grade === g.grade }"
          :aria-pressed="grade === g.grade"
          @click="pickGrade(g.grade)"
        >
          <b>{{ GRADE_NAME[g.grade] ?? g.grade + '年级' }}</b>
          <small>{{ g.subjectCount }} 科 · {{ g.questionCount }} 题</small>
        </button>
      </div>

      <h3 class="step">
        <span class="num">2</span>我想先学
        <small v-if="current">共 {{ current.subjectCount }} 科 · {{ current.questionCount }} 题</small>
      </h3>
      <div class="subj-grid" role="group" aria-label="选择首选学科">
        <button
          v-for="s in subjects"
          :key="s.subject"
          type="button"
          class="subj-btn"
          :class="{ on: subject === s.subject }"
          :aria-pressed="subject === s.subject"
          @click="pickSubject(s.subject)"
        >
          {{ s.subject }}
          <small>{{ s.count }} 题</small>
        </button>
      </div>

      <p class="tip">只保存偏好，进入首页后再决定练什么{{ edit ? '；换科不会清空已有的练习记录。' : '。' }}</p>
      <p v-if="errorMsg" class="err" role="alert">{{ errorMsg }}</p>

      <div class="foot">
        <button class="btn-primary" type="button" :disabled="!canSave || saving" @click="save">
          {{ saving ? '保存中…' : edit ? '保存修改' : '保存并进入首页 →' }}
        </button>
        <button v-if="edit" class="btn-text" type="button" :disabled="saving" @click="emit('cancel')">先不改了</button>
      </div>
    </template>
  </div>
</template>

<style scoped>
.setup { display: block; padding-top: 2px; }
.brand-row { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 14px 2px 12px; }
.brand { display: flex; align-items: center; gap: 11px; }
.mark {
  position: relative; width: 38px; height: 38px; flex: none; border-radius: 50%;
  background: radial-gradient(circle at 34% 30%, #ffc56b, #ff9a1f 72%);
  transform: rotate(-8deg);
  box-shadow: 0 6px 14px -8px rgba(238, 134, 20, 0.85);
}
.mark::after {
  content: ""; position: absolute; top: -5px; right: 3px; width: 16px; height: 10px;
  background: linear-gradient(135deg, #2aa06c, #167a52); border-radius: 100% 0 100% 0; transform: rotate(12deg);
}
.brand-text h1 { font-size: 20px; font-weight: 800; line-height: 1.2; letter-spacing: 0.3px; }
.brand-text p { font-size: 12.5px; color: var(--muted); margin-top: 1px; }
.badge { flex: none; font-size: 12px; font-weight: 700; color: #9a5a08; background: var(--orange-100); padding: 4px 10px; border-radius: 999px; }

.hero {
  display: flex; align-items: center; gap: 10px; padding: 16px 14px 16px 18px;
  border-radius: 22px; background: #D6F2E5; color: #142F30;
}
.hero-text { flex: 1; min-width: 0; }
.hero h2 { font-size: 21px; font-weight: 800; line-height: 1.3; }
.hero p { margin-top: 6px; font-size: 13.5px; line-height: 1.6; color: #3d5750; }
.hero-art { width: 86px; height: 86px; flex: none; }
.hero-vol {
  flex: none; align-self: center; min-height: 40px; padding: 0 13px; border-radius: 13px;
  background: #0b5c46; color: #fff; font-size: 13.5px; font-weight: 800; font-variant-numeric: tabular-nums;
}

.step { display: flex; align-items: center; gap: 8px; margin: 20px 2px 10px; font-size: 16px; font-weight: 800; color: #142F30; }
.step .num { width: 22px; height: 22px; border-radius: 50%; flex: none; display: grid; place-items: center; background: #006C58; color: #fff; font-size: 12.5px; font-weight: 800; }
.step small { margin-left: auto; font-size: 12px; font-weight: 500; color: var(--muted); }

.grade-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; }
.grade-btn {
  min-height: 70px; padding: 10px 6px; border-radius: 16px; background: #fff; border: 1.5px solid var(--line);
  display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 3px;
  transition: border-color 0.16s, background 0.16s, box-shadow 0.16s, transform 0.1s;
}
.grade-btn b { font-size: 15.5px; font-weight: 800; color: #142F30; }
.grade-btn small { font-size: 11.5px; color: var(--muted); font-variant-numeric: tabular-nums; }
.grade-btn:active { transform: scale(0.98); }
.grade-btn.on { border-color: #006C58; background: #eef9f4; box-shadow: inset 0 0 0 1px #006C58; }
.grade-btn.on b { color: #006C58; }

.subj-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; }
.subj-btn {
  min-height: 58px; padding: 8px 4px; border-radius: 15px; background: #fff; border: 1.5px solid var(--line);
  display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 2px;
  font-size: 14.5px; font-weight: 700; color: #142F30; line-height: 1.3;
  transition: border-color 0.16s, background 0.16s, box-shadow 0.16s, transform 0.1s;
}
.subj-btn small { font-size: 11.5px; font-weight: 500; color: var(--muted); font-variant-numeric: tabular-nums; }
.subj-btn:active { transform: scale(0.98); }
.subj-btn.on { border-color: #006C58; background: #eef9f4; color: #006C58; box-shadow: inset 0 0 0 1px #006C58; }
.subj-btn.on small { color: #00795f; }

.tip { margin: 14px 2px 0; font-size: 12.5px; line-height: 1.65; color: var(--muted); }
.err { margin: 10px 2px 0; padding: 9px 12px; border-radius: 12px; background: var(--red-50); color: #8f2f1c; font-size: 13.5px; }

.foot {
  position: sticky; bottom: 0; z-index: 5; margin: 16px -16px 0; padding: 12px 16px calc(12px + env(safe-area-inset-bottom, 0px));
  background: linear-gradient(to top, var(--page) 72%, rgba(247, 250, 248, 0)); display: flex; flex-direction: column; align-items: center; gap: 4px;
}
.foot .btn-primary { max-width: 420px; }
.foot .btn-text { min-height: 40px; }
</style>
