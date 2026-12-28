<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue'

interface GradeOption {
  grade: number
  subjects: { subject: string; count: number }[]
}

const props = defineProps<{
  modelValue: number
  grades: GradeOption[]
  attempted?: (grade: number) => number
}>()

const emit = defineEmits<{
  (e: 'update:modelValue', grade: number): void
}>()

const GRADE_NAME: Record<number, string> = { 7: '七年级', 8: '八年级', 9: '九年级' }
const uid = useId()
const listboxId = 'gsel-list-' + uid

const root = ref<HTMLElement | null>(null)
const btn = ref<HTMLButtonElement | null>(null)
const open = ref(false)
const activeIndex = ref(0)

const options = computed(() =>
  props.grades.map((g) => ({
    grade: g.grade,
    name: GRADE_NAME[g.grade] ?? g.grade + '年级',
    icon: String(g.grade),
    subjects: g.subjects.length,
    questions: g.subjects.reduce((n, s) => n + s.count, 0),
  })),
)

const selectedIndex = computed(() => {
  const i = options.value.findIndex((o) => o.grade === props.modelValue)
  return i >= 0 ? i : 0
})

const current = computed(() => options.value[selectedIndex.value] ?? null)
const totalGrades = computed(() => options.value.length)

function attemptedOf(grade: number): number | null {
  if (!props.attempted) return null
  return props.attempted(grade)
}

function itemId(grade: number): string {
  return 'gsel-opt-' + uid + '-' + grade
}

function clampActive(index: number) {
  const n = options.value.length
  if (!n) {
    activeIndex.value = 0
    return
  }
  activeIndex.value = (index + n) % n
}

function openMenu() {
  if (!options.value.length) return
  activeIndex.value = selectedIndex.value
  open.value = true
}

function closeMenu(restoreFocus = false) {
  if (!open.value) return
  open.value = false
  if (restoreFocus) nextTick(() => btn.value?.focus())
}

function toggleMenu() {
  if (open.value) closeMenu()
  else openMenu()
}

function choose(grade: number) {
  if (grade !== props.modelValue) emit('update:modelValue', grade)
  closeMenu(true)
}

function onButtonClick() {
  toggleMenu()
}

function onButtonKeydown(e: KeyboardEvent) {
  const key = e.key
  if (!open.value) {
    if (key === 'ArrowDown' || key === 'ArrowUp') {
      e.preventDefault()
      openMenu()
      if (key === 'ArrowUp') clampActive((selectedIndex.value - 1 + options.value.length) % options.value.length)
    } else if (key === 'Home' || key === 'End') {
      e.preventDefault()
      openMenu()
      clampActive(key === 'Home' ? 0 : options.value.length - 1)
    }
    return
  }
  if (key === 'ArrowDown') {
    e.preventDefault()
    clampActive(activeIndex.value + 1)
  } else if (key === 'ArrowUp') {
    e.preventDefault()
    clampActive(activeIndex.value - 1)
  } else if (key === 'Home') {
    e.preventDefault()
    clampActive(0)
  } else if (key === 'End') {
    e.preventDefault()
    clampActive(options.value.length - 1)
  } else if (key === 'Enter' || key === ' ') {
    e.preventDefault()
    const opt = options.value[activeIndex.value]
    if (opt) choose(opt.grade)
  } else if (key === 'Escape') {
    e.preventDefault()
    e.stopPropagation()
    closeMenu(true)
  } else if (key === 'Tab') {
    closeMenu()
  }
}

function onDocPointerDown(e: PointerEvent) {
  if (!open.value) return
  const target = e.target as Node | null
  if (target && root.value && root.value.contains(target)) return
  closeMenu()
}

watch(
  () => [props.modelValue, props.grades.length],
  () => {
    if (open.value) clampActive(selectedIndex.value)
    else clampActive(selectedIndex.value)
  },
)

onMounted(() => document.addEventListener('pointerdown', onDocPointerDown, true))
onBeforeUnmount(() => document.removeEventListener('pointerdown', onDocPointerDown, true))
</script>

<template>
  <div ref="root" class="gsel">
    <button
      ref="btn"
      type="button"
      class="gsel-btn"
      :class="{ open }"
      aria-haspopup="listbox"
      :aria-expanded="open ? 'true' : 'false'"
      :aria-controls="listboxId"
      aria-label="选择年级"
      @click="onButtonClick"
      @keydown="onButtonKeydown"
    >
      <span class="g-ico" aria-hidden="true">{{ current?.icon ?? '—' }}</span>
      <span class="g-name">{{ current?.name ?? '选择年级' }}</span>
      <span v-if="current" class="g-sub">{{ current.subjects }} 个学科 · {{ current.questions }} 题</span>
      <span class="g-chev" aria-hidden="true">
        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="m6 9 6 6 6-6" /></svg>
      </span>
    </button>

    <div v-if="open" :id="listboxId" class="gsel-menu" role="listbox" aria-label="选择年级">
      <div class="m-head" aria-hidden="true">
        <span>选择年级</span>
        <span>共 {{ totalGrades }} 个年级</span>
      </div>
      <button
        v-for="(o, i) in options"
        :id="itemId(o.grade)"
        :key="o.grade"
        type="button"
        role="option"
        class="g-opt"
        :class="{ sel: o.grade === modelValue, hover: activeIndex === i }"
        :aria-selected="o.grade === modelValue ? 'true' : 'false'"
        tabindex="-1"
        @mouseenter="activeIndex = i"
        @click="choose(o.grade)"
      >
        <span class="g-ico" aria-hidden="true">{{ o.icon }}</span>
        <span class="g-txt">
          <b>{{ o.name }}</b>
          <small>
            {{ o.subjects }} 个学科 · {{ o.questions }} 题
            <template v-if="attemptedOf(o.grade) !== null">
              · <em v-if="(attemptedOf(o.grade) ?? 0) > 0">已练 {{ attemptedOf(o.grade) }} 题</em><span v-else class="g-idle">未开始</span>
            </template>
          </small>
        </span>
        <span class="g-check" aria-hidden="true">
          <svg v-if="o.grade === modelValue" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"><path d="m5 12.5 4.5 4.5L19 7.5" /></svg>
        </span>
      </button>
    </div>
  </div>
</template>

<style scoped>
.gsel { position: relative; }
.gsel-btn {
  width: 100%;
  height: 52px;
  border-radius: 16px;
  border: 1px solid #d3e1db;
  background: #fff;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 0 12px 0 10px;
  box-shadow: 0 8px 18px -15px rgba(18, 51, 44, 0.5);
  text-align: left;
  transition: border-color 0.16s, box-shadow 0.16s, background 0.16s;
}
.gsel-btn:hover { border-color: #b9d8cd; }
.gsel-btn:focus-visible { outline: none; border-color: #7ec9b3; box-shadow: 0 0 0 3px rgba(10, 143, 116, 0.14); }
.gsel-btn .g-ico {
  width: 32px;
  height: 32px;
  flex: none;
  border-radius: 10px;
  display: grid;
  place-items: center;
  font-size: 14px;
  font-weight: 800;
  color: #fff;
  background: linear-gradient(140deg, #10a080, #076b56);
  font-variant-numeric: tabular-nums;
}
.gsel-btn .g-name { font-size: 15.5px; font-weight: 800; color: var(--ink); white-space: nowrap; }
.gsel-btn .g-sub { font-size: 12px; color: var(--muted); margin-left: 2px; white-space: nowrap; font-variant-numeric: tabular-nums; }
.gsel-btn .g-chev {
  margin-left: auto;
  color: #557069;
  display: grid;
  place-items: center;
  flex: none;
  width: 26px;
  height: 26px;
  border-radius: 8px;
  background: #f1f6f3;
  transition: transform 0.18s, background 0.18s, color 0.18s;
}
.gsel-btn.open { border-color: #7ec9b3; box-shadow: 0 0 0 3px rgba(10, 143, 116, 0.14); }
.gsel-btn.open .g-chev { background: var(--green-50); color: var(--green-700); transform: rotate(180deg); }

.gsel-menu {
  position: absolute;
  left: 0;
  right: 0;
  top: 58px;
  z-index: 20;
  background: #fff;
  border: 1px solid var(--line);
  border-radius: 18px;
  padding: 8px;
  box-shadow: 0 26px 50px -22px rgba(18, 51, 44, 0.42), 0 2px 6px rgba(18, 51, 44, 0.06);
}
.gsel-menu .m-head { display: flex; justify-content: space-between; gap: 8px; padding: 4px 8px 7px; font-size: 11.5px; color: var(--muted); }
.g-opt {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  min-height: 54px;
  padding: 9px 8px;
  border-radius: 13px;
  text-align: left;
  transition: background 0.12s;
}
.g-opt + .g-opt { margin-top: 2px; }
.g-opt .g-ico {
  width: 36px;
  height: 36px;
  flex: none;
  border-radius: 11px;
  display: grid;
  place-items: center;
  font-size: 15px;
  font-weight: 800;
  color: var(--green-700);
  background: var(--green-50);
  font-variant-numeric: tabular-nums;
}
.g-opt .g-txt { min-width: 0; flex: 1; }
.g-opt b { display: block; font-size: 14.5px; font-weight: 800; color: var(--ink); line-height: 1.4; }
.g-opt small { display: block; font-size: 12px; color: var(--muted); margin-top: 1px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; font-variant-numeric: tabular-nums; }
.g-opt small em { font-style: normal; color: #c46f0a; font-weight: 700; }
.g-opt small .g-idle { color: var(--muted); }
.g-opt .g-check { width: 22px; height: 22px; flex: none; border-radius: 50%; display: grid; place-items: center; }
.g-opt.sel { background: #e9f6f1; }
.g-opt.sel .g-ico { background: linear-gradient(140deg, #10a080, #076b56); color: #fff; }
.g-opt.sel .g-check { background: var(--green-600); color: #fff; }
.g-opt.hover { background: #f5f9f7; }
.g-opt:focus-visible { outline: none; }
</style>
