<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { VolumeSummary } from '../api'

const props = defineProps<{
  open: boolean
  /** 当前生效册别；null 表示尚未保存（面板里不预选） */
  current: { grade: number; term: 'up' | 'down' } | null
  volumes: VolumeSummary[]
  /** 保存中：主按钮置灰 */
  busy?: boolean
}>()

const emit = defineEmits<{
  (e: 'close'): void
  (e: 'enter', payload: { grade: number; term: 'up' | 'down' }): void
  (e: 'edit-prefs'): void
  (e: 'notify', text: string): void
}>()

const GRADE_NAME: Record<number, string> = { 7: '七年级', 8: '八年级', 9: '九年级' }

/** 面板内选中的册别；打开时跟随当前册 */
const picked = ref<{ grade: number; term: 'up' | 'down' } | null>(props.current)
watch(
  () => props.open,
  (o) => {
    if (o) picked.value = props.current
  },
)

const byCell = computed(() => {
  const map = new Map<string, VolumeSummary>()
  for (const v of props.volumes) map.set(v.grade + '|' + v.term, v)
  return map
})

function cell(grade: number, term: 'up' | 'down'): VolumeSummary | null {
  return byCell.value.get(grade + '|' + term) ?? null
}

/** 列头 {n} 科：该年级两册中可练学科数的较大值（如实来自题库统计） */
function gradeSubjects(grade: number): number {
  return Math.max(cell(grade, 'up')?.subjectCount ?? 0, cell(grade, 'down')?.subjectCount ?? 0)
}

function pick(grade: number, term: 'up' | 'down') {
  const v = cell(grade, term)
  if (!v || !v.available) {
    emit('notify', '本册即将上线，换一册看看')
    return
  }
  picked.value = { grade, term }
}

function isPicked(grade: number, term: 'up' | 'down'): boolean {
  return !!picked.value && picked.value.grade === grade && picked.value.term === term
}

function isCurrent(grade: number, term: 'up' | 'down'): boolean {
  return !!props.current && props.current.grade === grade && props.current.term === term
}

function progressPct(v: VolumeSummary | null): number {
  if (!v || !v.questionCount) return 0
  return Math.min(100, Math.round((v.attempted / v.questionCount) * 100))
}

const pickedLabel = computed(() => {
  if (!picked.value) return ''
  const g = GRADE_NAME[picked.value.grade] ?? picked.value.grade + '年级'
  return g + (picked.value.term === 'up' ? '上册' : '下册')
})
</script>

<template>
  <Teleport to="body">
    <Transition name="vs">
      <div v-if="open" class="vs-mask" @click.self="emit('close')">
        <section class="vs-sheet" role="dialog" aria-modal="true" aria-label="选择学习册别">
          <i class="vs-grip" aria-hidden="true"></i>
          <header class="vs-head">
            <h2>选择学习册别</h2>
            <p>切换后，首页、练习、速记都会同步到这一册</p>
          </header>

          <div class="vs-grid" role="group" aria-label="六册矩阵">
            <span class="vs-corner">册别</span>
            <span v-for="g in [7, 8, 9]" :key="'h' + g" class="vs-colhead">
              <b>{{ GRADE_NAME[g] }}</b>
              <small>{{ gradeSubjects(g) }} 科</small>
            </span>

            <template v-for="term in (['up', 'down'] as const)" :key="term">
              <span class="vs-rowhead" :class="term">{{ term === 'up' ? '上册' : '下册' }}</span>
              <button
                v-for="g in [7, 8, 9]"
                :key="term + g"
                type="button"
                class="vs-cell"
                :class="{ picked: isPicked(g, term), cur: isCurrent(g, term), empty: !(cell(g, term)?.available) }"
                :aria-pressed="isPicked(g, term)"
                :aria-label="(cell(g, term)?.label ?? '') + '，' + (cell(g, term)?.subjectCount ?? 0) + ' 科 ' + (cell(g, term)?.questionCount ?? 0) + ' 题'"
                @click="pick(g, term)"
              >
                <span v-if="isCurrent(g, term)" class="vs-check" aria-hidden="true">✓</span>
                <b>{{ cell(g, term)?.label ?? GRADE_NAME[g] }}</b>
                <small>{{ cell(g, term)?.subjectCount ?? 0 }} 科 · {{ cell(g, term)?.questionCount ?? 0 }} 题</small>
                <span class="vs-bar" aria-hidden="true"><i :style="{ width: progressPct(cell(g, term)) + '%' }"></i></span>
                <small class="vs-done" v-if="cell(g, term)?.available">已练 {{ cell(g, term)!.attempted }} 题</small>
                <small class="vs-soon" v-else>即将上线</small>
              </button>
            </template>
          </div>

          <p class="vs-tip">9 月–次年 1 月默认「上册」，2–7 月默认「下册」；灰底虚线册别暂无题目，点击会提示「即将上线」。</p>

          <button class="vs-enter" type="button" :disabled="!picked || busy" @click="picked && emit('enter', picked)">
            {{ busy ? '切换中…' : '进入 ' + (pickedLabel || '…') + ' →' }}
          </button>
          <p class="vs-save-note">
            选择会被记住，下次打开仍是这一册。
            <button class="vs-edit" type="button" @click="emit('edit-prefs')">调整首选学科 →</button>
          </p>
        </section>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.vs-mask {
  position: fixed; inset: 0; z-index: 60; background: rgba(10, 30, 24, 0.45);
  display: flex; align-items: flex-end; justify-content: center;
}
.vs-sheet {
  width: 100%; max-width: 560px; max-height: 86vh; overflow-y: auto;
  background: #fff; border-radius: 24px 24px 0 0; padding: 10px 18px calc(16px + env(safe-area-inset-bottom, 0px));
  box-shadow: 0 -18px 44px -20px rgba(10, 30, 24, 0.5);
}
.vs-grip { display: block; width: 40px; height: 4px; border-radius: 99px; background: #dfe8e4; margin: 4px auto 10px; }
.vs-head h2 { font-size: 19px; font-weight: 800; color: #142F30; }
.vs-head p { margin-top: 3px; font-size: 12.5px; color: var(--muted); }

.vs-grid { display: grid; grid-template-columns: 52px repeat(3, 1fr); gap: 8px; margin-top: 14px; }
.vs-corner { display: grid; place-items: center; font-size: 11.5px; color: var(--muted); }
.vs-colhead { display: flex; flex-direction: column; align-items: center; gap: 1px; padding: 2px 0 4px; }
.vs-colhead b { font-size: 13.5px; font-weight: 800; color: #142F30; }
.vs-colhead small { font-size: 11px; color: var(--muted); font-variant-numeric: tabular-nums; }
.vs-rowhead { display: grid; place-items: center; border-radius: 12px; font-size: 12.5px; font-weight: 800; }
.vs-rowhead.up { background: #fdeeda; color: #b3660a; }
.vs-rowhead.down { background: #ddf3e9; color: #0b6b52; }

.vs-cell {
  position: relative; display: flex; flex-direction: column; align-items: flex-start; gap: 2px;
  min-height: 76px; padding: 8px 9px 7px; border-radius: 14px; background: #fff;
  border: 1.5px solid var(--line); text-align: left; transition: border-color 0.16s, background 0.16s, transform 0.1s;
}
.vs-cell:active { transform: scale(0.98); }
.vs-cell b { font-size: 14.5px; font-weight: 800; color: #142F30; }
.vs-cell small { font-size: 11px; color: var(--muted); font-variant-numeric: tabular-nums; }
.vs-bar { display: block; width: 100%; height: 4px; border-radius: 99px; background: #e9f0ec; overflow: hidden; margin-top: 2px; }
.vs-bar i { display: block; height: 100%; border-radius: 99px; background: linear-gradient(90deg, #f5a623, #ee8614); }
.vs-done { color: #b3660a; font-weight: 700; }
.vs-cell.picked { border-color: #f08a12; box-shadow: inset 0 0 0 1px #f08a12; background: #fffaf2; }
.vs-cell.cur { border-color: #f08a12; }
.vs-cell.empty { background: #f4f7f5; border-style: dashed; border-color: #d7e2dc; }
.vs-cell.empty b { color: #9fb0a9; }
.vs-soon { color: #9fb0a9; }
.vs-check {
  position: absolute; top: -6px; right: -6px; width: 20px; height: 20px; border-radius: 50%;
  display: grid; place-items: center; background: #f08a12; color: #fff; font-size: 12px; font-weight: 800;
}

.vs-tip { margin-top: 12px; padding: 9px 11px; border-radius: 12px; background: var(--orange-100); color: #7a5214; font-size: 12px; line-height: 1.6; }
.vs-enter {
  width: 100%; min-height: 50px; margin-top: 12px; border-radius: 16px;
  background: #0b5c46; color: #fff; font-size: 16px; font-weight: 800;
}
.vs-enter:disabled { opacity: 0.55; }
.vs-save-note { margin-top: 10px; text-align: center; font-size: 12px; color: var(--muted); }
.vs-edit { font-size: 12px; font-weight: 700; color: #006C58; }
.vs-edit:hover { text-decoration: underline; }

.vs-enter-active, .vs-leave-active { transition: opacity 0.2s ease; }
.vs-enter-active .vs-sheet, .vs-leave-active .vs-sheet { transition: transform 0.24s cubic-bezier(0.3, 0.7, 0.3, 1); }
.vs-enter-from, .vs-leave-to { opacity: 0; }
.vs-enter-from .vs-sheet, .vs-leave-to .vs-sheet { transform: translateY(40px); }
</style>
