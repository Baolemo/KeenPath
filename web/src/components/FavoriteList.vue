<script setup lang="ts">
import { computed, onActivated, onMounted, ref, watch } from 'vue'
import * as api from '../api'
import type { PublicQuestion, Term } from '../api'
import QuizSession from './QuizSession.vue'

const props = defineProps<{
  /** 当前册别（来自首页已保存偏好）；null 表示偏好未就绪 */
  volume: { grade: number; term: Term } | null
  favoriteIds: string[]
}>()

const emit = defineEmits<{
  (e: 'toggle-favorite', q: PublicQuestion): void
  (e: 'notify', text: string): void
  (e: 'changed'): void
  (e: 'back'): void
  (e: 'open-volume-sheet'): void
}>()

const scope = ref<'current' | 'all'>('current')
const allItems = ref<PublicQuestion[]>([])
const loading = ref(false)
const loadError = ref('')
const sessionQuestions = ref<PublicQuestion[] | null>(null)
let loadSeq = 0

const volLabel = computed(() => (props.volume ? api.volumeLabel(props.volume.grade, props.volume.term) : ''))

/** 当前册 = 服务端按册过滤 + 客户端按年级过滤（收藏接口只有册别维度） */
const items = computed(() => {
  if (scope.value === 'current' && props.volume) {
    return allItems.value.filter((x) => x.grade === props.volume!.grade && (x as { term?: Term }).term === props.volume!.term)
  }
  return allItems.value
})

async function load() {
  const seq = ++loadSeq
  loading.value = true
  loadError.value = ''
  try {
    const term = scope.value === 'current' ? props.volume?.term : undefined
    const res = await api.getFavorites(term)
    if (seq !== loadSeq) return
    allItems.value = res.items
  } catch (e) {
    if (seq === loadSeq) loadError.value = (e as Error).message || '加载失败'
  } finally {
    if (seq === loadSeq) loading.value = false
  }
}

onMounted(load)
onActivated(() => {
  if (!sessionQuestions.value) load()
})

watch(
  () => [props.volume, scope.value] as const,
  ([v, s]) => {
    if (s === 'current' && !v) return
    if (s === 'all') return
    load()
  },
)

function setScope(s: 'current' | 'all') {
  if (scope.value === s) return
  scope.value = s
  load()
}

function volOf(q: PublicQuestion): string {
  return api.volumeLabel(q.grade, (q as { term?: Term }).term ?? 'up')
}

// 在列表里取消收藏后，立即从列表移除
watch(
  () => props.favoriteIds,
  (ids) => {
    if (sessionQuestions.value) return
    const before = items.value.length
    allItems.value = allItems.value.filter((x) => ids.includes(x.id))
    if (items.value.length !== before) emit('changed')
  },
)

function startSession() {
  if (!items.value.length) return
  sessionQuestions.value = items.value.map((x) => ({ ...x }))
}

function exitSession() {
  sessionQuestions.value = null
  load()
}

async function refreshFromServer() {
  await load()
  if (sessionQuestions.value) {
    sessionQuestions.value = items.value.length ? items.value.map((x) => ({ ...x })) : null
  }
}
</script>

<template>
  <div class="favorites">
    <template v-if="sessionQuestions">
      <div class="session-head">
        <button class="back" @click="exitSession">← 返回收藏</button>
        <span class="tag warm">收藏练习 · 共 {{ sessionQuestions.length }} 题</span>
      </div>
      <QuizSession
        :questions="sessionQuestions"
        :favorite-ids="favoriteIds"
        mode="favorites"
        @toggle-favorite="emit('toggle-favorite', $event)"
        @exit="exitSession"
        @refresh="refreshFromServer"
      />
    </template>

    <template v-else>
      <div class="fav-top">
        <button class="back" type="button" @click="emit('back')">← 返回首页</button>
      </div>
      <div class="page-head">
        <h2>收藏</h2>
        <p>收藏的题目可以随时组成一组来练习；取消收藏后会自动移出。</p>
      </div>

      <div class="scope-row">
        <button v-if="volLabel" class="vol-chip" type="button" :aria-label="'当前册别 ' + volLabel + '，点击切换'" @click="emit('open-volume-sheet')">
          <i class="vc-badge" aria-hidden="true">{{ volLabel }}</i>
          <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6" /></svg>
        </button>
        <div class="seg scope-seg" role="tablist" aria-label="收藏范围">
          <button role="tab" :aria-selected="scope === 'current'" :class="{ active: scope === 'current' }" @click="setScope('current')">当前册</button>
          <button role="tab" :aria-selected="scope === 'all'" :class="{ active: scope === 'all' }" @click="setScope('all')">全部</button>
        </div>
      </div>

      <section v-if="loading && !items.length" class="loading"><span class="spinner"></span>正在加载收藏…</section>

      <section v-else-if="loadError" class="state">
        <div class="ico warm" aria-hidden="true">!</div>
        <h3>收藏加载失败</h3>
        <p>{{ loadError }}</p>
        <div class="actions"><button class="btn-secondary" @click="load">重试</button></div>
      </section>

      <section v-else-if="!items.length" class="state">
        <div class="ico warm" aria-hidden="true">
          <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="m12 3.6 2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 17l-5.2 2.7 1-5.8-4.3-4.1 5.9-.9z" /></svg>
        </div>
        <h3>{{ scope === 'current' ? '本册暂无收藏' : '还没有收藏的题目' }}</h3>
        <p>{{ scope === 'current' ? '本册收藏的题目会出现在这里；也可以切到「全部」查看其它册的收藏。' : '刷题时点题目右上角的「☆ 收藏」，好题就会出现在这里。' }}</p>
      </section>

      <template v-else>
        <ul class="fav-list">
          <li v-for="q in items" :key="q.id" class="card fav-item">
            <div class="fi-tags">
              <span class="tag">{{ q.topic }}</span>
              <span class="tag gray">{{ q.subject }}</span>
              <span class="tag vol">{{ volOf(q) }}</span>
            </div>
            <p class="fi-prompt">{{ q.prompt }}</p>
            <div class="fi-foot">
              <button class="btn-text remove" @click="emit('toggle-favorite', q)">取消收藏</button>
            </div>
          </li>
        </ul>
        <div class="start-bar">
          <button class="btn-primary" :disabled="!items.length" @click="startSession">开始练习（{{ items.length }} 题）</button>
        </div>
      </template>
    </template>
  </div>
</template>

<style scoped>
.favorites { display: block; }
.fav-top { margin: 2px 2px 6px; }
.page-head { margin: 2px 2px 14px; }
.page-head h2 { font-size: 22px; font-weight: 800; letter-spacing: 0.2px; }
.page-head p { margin-top: 4px; font-size: 14px; color: var(--muted); }

.scope-row { display: flex; align-items: center; gap: 9px; }
.vol-chip {
  display: inline-flex; align-items: center; gap: 5px; min-height: 42px; padding: 4px 10px 4px 5px;
  border-radius: 14px; background: #fff; border: 1px solid var(--line); flex: none;
}
.vc-badge {
  font-style: normal; min-width: 32px; min-height: 32px; padding: 0 6px; border-radius: 11px;
  display: grid; place-items: center; background: #0b5c46; color: #fff; font-size: 12.5px; font-weight: 800;
}
.vol-chip svg { color: var(--muted); }
.scope-seg { flex: 1; min-width: 0; }

.fav-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 12px; }
.fav-item { padding: 15px 16px 8px; }
.fi-tags { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; }
.tag.vol { background: #fdeeda; color: #b3660a; }
.fi-prompt { margin-top: 9px; font-size: 16px; line-height: 1.6; font-weight: 600; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; overflow-wrap: anywhere; }
.fi-foot { display: flex; justify-content: flex-end; margin-top: 2px; }
.remove { color: var(--muted); font-size: 13.5px; }
.remove:hover { color: #b3660a; background: var(--orange-100); }
.start-bar { position: sticky; bottom: calc(var(--tabbar-h) + env(safe-area-inset-bottom, 0px) + 10px); margin-top: 16px; padding: 10px; border-radius: 22px; background: rgba(247, 250, 248, 0.86); backdrop-filter: blur(10px); -webkit-backdrop-filter: blur(10px); }
.session-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin: 0 2px 12px; }
.back { min-height: 40px; padding: 0 10px 0 4px; border-radius: 10px; font-size: 14.5px; font-weight: 600; color: var(--green-800); }
.back:hover { background: var(--green-50); }
</style>
