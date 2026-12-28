<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import * as api from '../api'
import type { User, WechatConfig } from '../api'

const emit = defineEmits<{ (e: 'authed', user: User, isNew: boolean): void; (e: 'open-legal', type: string): void }>()

/** 模拟微信身份：2–64 位字母、数字、下划线、点或短横线（与服务端校验一致） */
const WXID_RE = /^[A-Za-z0-9_.-]{2,64}$/
const MOCK_PRESETS = [
  { key: 'demo_student_a', label: '演示学生 A' },
  { key: 'demo_student_b', label: '演示学生 B' },
  { key: 'demo_student_c', label: '演示学生 C' },
]

const config = ref<WechatConfig | null>(null)
const configLoading = ref(true)
const configError = ref('')

const wxid = ref('')
const loading = ref(false)
const error = ref('')

const isMock = computed(() => !!config.value && !config.value.enabled)
const validWxid = computed(() => WXID_RE.test(wxid.value.trim()))

async function loadConfig() {
  configLoading.value = true
  configError.value = ''
  try {
    config.value = await api.getWechatConfig()
  } catch (e) {
    config.value = null
    configError.value = (e as Error).message || '无法获取登录配置，请稍后重试'
  } finally {
    configLoading.value = false
  }
}

onMounted(loadConfig)

function pickPreset(key: string) {
  wxid.value = key
  error.value = ''
}

/** 跳转微信开放平台授权页（真实扫码登录）。拿到的 state 由服务端一次性保存，5 分钟有效。 */
async function redirectToWechat() {
  const r = await api.wechatAuthorize()
  if (r.authorizeUrl) {
    window.location.href = r.authorizeUrl
    return
  }
  // 服务端配置在页面打开期间发生了变化：同步最新配置
  config.value = { enabled: false, mock: true }
  error.value = '微信登录尚未配置，已切换为测试模式，请重新点击登录'
}

/** 测试模式：先用一次性 state，再用模拟微信身份登录 / 自动注册 */
async function onMockLogin() {
  error.value = ''
  const id = wxid.value.trim()
  if (!WXID_RE.test(id)) {
    error.value = '请输入模拟微信身份（2–64 位字母、数字、下划线、点或短横线，如 test_wx_01）'
    return
  }
  loading.value = true
  try {
    const a = await api.wechatAuthorize()
    if (a.authorizeUrl) {
      window.location.href = a.authorizeUrl
      return
    }
    const r = await api.wechatMockLogin(a.state, id)
    api.setToken(r.token)
    emit('authed', r.user, !!r.isNew)
  } catch (e) {
    error.value = (e as Error).message || '登录失败，请重试'
  } finally {
    loading.value = false
  }
}

async function onWechatLogin() {
  error.value = ''
  loading.value = true
  try {
    await redirectToWechat()
  } catch (e) {
    error.value = (e as Error).message || '微信登录发起失败，请重试'
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <section class="login">
    <div class="hero">
      <span class="mark" aria-hidden="true"></span>
      <div class="hero-text">
        <h1>小橘练习</h1>
        <p>初中四选一 · 刷题</p>
      </div>
      <span class="badge">测试版</span>
    </div>

    <div class="card login-card">
      <div class="login-title">
        <span class="wx-ico" aria-hidden="true">
          <svg viewBox="0 0 24 24"><path d="M9.2 4C5.2 4 2 6.7 2 10c0 1.9 1.1 3.6 2.8 4.7L4 17l2.6-1.3c.8.2 1.7.3 2.6.3h.5c-.2-.5-.3-1.1-.3-1.7 0-3.2 3.1-5.8 6.9-5.8h.5C16.1 5.9 12.9 4 9.2 4Zm-2.4 4.2a1.1 1.1 0 1 1 0-2.2 1.1 1.1 0 0 1 0 2.2Zm4.8 0a1.1 1.1 0 1 1 0-2.2 1.1 1.1 0 0 1 0 2.2Z" /><path d="M22 14.3c0-2.8-2.7-5-6.1-5s-6.1 2.2-6.1 5 2.7 5 6.1 5c.7 0 1.4-.1 2.1-.3l2.2 1.1-.6-1.9c1.5-.9 2.4-2.3 2.4-3.9Zm-8.1-1a.9.9 0 1 1 0-1.8.9.9 0 0 1 0 1.8Zm4 0a.9.9 0 1 1 0-1.8.9.9 0 0 1 0 1.8Z" /></svg>
        </span>
        <h2>微信登录</h2>
      </div>

      <div v-if="configLoading" class="loading-line" role="status">正在获取登录方式…</div>

      <div v-else-if="configError" class="config-err">
        <div class="err" role="alert">{{ configError }}</div>
        <button class="btn-primary" type="button" @click="loadConfig">重试</button>
      </div>

      <!-- 测试模式：未配置微信开放平台参数时，用模拟微信身份登录，方便本地演示 -->
      <template v-else-if="isMock">
        <div class="mock-note" role="note">
          <div class="mock-head">
            <span class="mock-dot" aria-hidden="true"></span>
            <b>测试模式·模拟微信登录</b>
          </div>
          <p>当前未配置微信开放平台参数（<code>WECHAT_APP_ID</code> / <code>WECHAT_APP_SECRET</code>），不会跳转微信。输入或选择一个「模拟微信身份」即可登录，仅供本地演示与测试；配置真实参数后会自动切换为微信扫码登录。</p>
        </div>

        <form class="form" novalidate @submit.prevent="onMockLogin">
          <label class="field">
            <span class="lab">模拟微信身份</span>
            <input
              v-model="wxid"
              class="inp"
              type="text"
              maxlength="64"
              autocomplete="off"
              autocapitalize="off"
              spellcheck="false"
              placeholder="例如 test_wx_01"
              aria-label="模拟微信身份"
              @input="error = ''"
            />
          </label>

          <div class="presets" aria-label="快速选择模拟微信身份">
            <button
              v-for="p in MOCK_PRESETS"
              :key="p.key"
              type="button"
              class="chip"
              :class="{ active: wxid.trim() === p.key }"
              :aria-pressed="wxid.trim() === p.key"
              @click="pickPreset(p.key)"
            >{{ p.label }}</button>
          </div>

          <div v-if="error" class="err" role="alert">{{ error }}</div>
          <button class="btn-primary mock-btn" type="submit" :disabled="loading || !validWxid">
            {{ loading ? '登录中…' : '模拟微信登录' }}
          </button>
          <p class="hint">每个模拟身份对应一位微信用户：首次登录自动创建账号，用户名随机生成（如「小橘123456」），之后可在「我的」里修改；同一身份再次登录会回到同一账号。不需要手机号，也不会收集手机号。</p>
        </form>
      </template>

      <!-- 已配置微信开放平台参数：跳转微信扫码授权页 -->
      <template v-else>
        <p class="lead">使用微信扫码登录，无需注册。首次登录自动创建账号，用户名随机生成（如「小橘123456」），登录后可在「我的」里修改。</p>
        <div v-if="error" class="err" role="alert">{{ error }}</div>
        <button class="btn-primary wx-btn" type="button" :disabled="loading" @click="onWechatLogin">
          <span class="wx-ico btn-ico" aria-hidden="true">
            <svg viewBox="0 0 24 24"><path d="M9.2 4C5.2 4 2 6.7 2 10c0 1.9 1.1 3.6 2.8 4.7L4 17l2.6-1.3c.8.2 1.7.3 2.6.3h.5c-.2-.5-.3-1.1-.3-1.7 0-3.2 3.1-5.8 6.9-5.8h.5C16.1 5.9 12.9 4 9.2 4Zm-2.4 4.2a1.1 1.1 0 1 1 0-2.2 1.1 1.1 0 0 1 0 2.2Zm4.8 0a1.1 1.1 0 1 1 0-2.2 1.1 1.1 0 0 1 0 2.2Z" /><path d="M22 14.3c0-2.8-2.7-5-6.1-5s-6.1 2.2-6.1 5 2.7 5 6.1 5c.7 0 1.4-.1 2.1-.3l2.2 1.1-.6-1.9c1.5-.9 2.4-2.3 2.4-3.9Zm-8.1-1a.9.9 0 1 1 0-1.8.9.9 0 0 1 0 1.8Zm4 0a.9.9 0 1 1 0-1.8.9.9 0 0 1 0 1.8Z" /></svg>
          </span>
          {{ loading ? '正在跳转微信…' : '微信扫码登录' }}
        </button>
        <p class="hint">点击后跳转到微信开放平台授权页，用微信扫描二维码并确认即可登录。登录即表示同意我们仅获取你的微信公开信息（头像、昵称）用于创建与展示账号。</p>
        <p class="legal-line">登录即表示同意<a href="#" @click.prevent="emit('open-legal', 'terms')">《用户协议》</a>和<a href="#" @click.prevent="emit('open-legal', 'privacy')">《隐私政策》</a>，首次登录后需确认同意。</p>
      </template>

      <p class="admin-link">管理员账号请到 <a href="/admin">管理后台</a> 登录</p>
    </div>
  </section>
</template>

<style scoped>
.login { padding: 34px 2px 20px; }
.hero { display: flex; align-items: center; gap: 11px; margin: 0 4px 20px; }
.mark {
  position: relative;
  width: 44px;
  height: 44px;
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
  width: 18px;
  height: 11px;
  background: linear-gradient(135deg, #2aa06c, #167a52);
  border-radius: 100% 0 100% 0;
  transform: rotate(12deg);
}
.hero-text { flex: 1; min-width: 0; }
.hero-text h1 { font-size: 22px; font-weight: 800; line-height: 1.2; letter-spacing: 0.3px; }
.hero-text p { font-size: 13px; color: var(--muted); margin-top: 2px; }
.badge { flex: none; font-size: 12px; font-weight: 700; color: #9a5a08; background: var(--orange-100); padding: 4px 10px; border-radius: 999px; }

.login-card { padding: 18px 16px 18px; }
.login-title { display: flex; align-items: center; gap: 9px; }
.login-title h2 { font-size: 18px; font-weight: 800; letter-spacing: 0.2px; }
.wx-ico { width: 26px; height: 26px; flex: none; display: grid; place-items: center; border-radius: 8px; background: #e8f8ef; }
.wx-ico svg { width: 19px; height: 19px; fill: #07a856; }
.wx-ico.btn-ico { background: rgba(255, 255, 255, 0.2); }
.wx-ico.btn-ico svg { fill: #fff; }
.lead { margin-top: 12px; font-size: 13.5px; line-height: 1.7; color: var(--ink-2); }

.loading-line { margin-top: 16px; font-size: 14px; color: var(--muted); text-align: center; padding: 18px 0 8px; }
.config-err { margin-top: 14px; display: flex; flex-direction: column; gap: 12px; }

.mock-note {
  margin-top: 13px;
  border: 1px dashed #e9a23b;
  background: #fff8ec;
  border-radius: 14px;
  padding: 11px 13px 12px;
}
.mock-head { display: flex; align-items: center; gap: 7px; }
.mock-head b { font-size: 14px; font-weight: 800; color: #8a4d05; letter-spacing: 0.2px; }
.mock-dot { width: 8px; height: 8px; border-radius: 50%; background: #e98a12; flex: none; box-shadow: 0 0 0 3px rgba(233, 138, 18, 0.18); }
.mock-note p { margin-top: 5px; font-size: 12.5px; line-height: 1.7; color: #8a6a3a; }
.mock-note code { font-family: Consolas, monospace; font-size: 11.5px; background: #ffefd3; color: #7a4706; padding: 1px 4px; border-radius: 4px; }

.form { margin-top: 14px; display: flex; flex-direction: column; gap: 12px; }
.field { display: flex; flex-direction: column; gap: 6px; }
.lab { font-size: 13px; font-weight: 700; color: var(--ink-2); padding-left: 2px; }
.inp {
  width: 100%;
  min-height: 48px;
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

.presets { display: flex; flex-wrap: wrap; gap: 8px; }
.chip {
  min-height: 34px;
  padding: 0 12px;
  border-radius: 999px;
  border: 1px solid var(--line-strong);
  background: #fff;
  color: var(--ink-2);
  font-size: 13px;
  font-weight: 700;
  transition: background 0.16s, border-color 0.16s, color 0.16s;
}
.chip:hover { background: #f4f8f6; }
.chip.active { background: var(--green-50); border-color: var(--green-600); color: var(--green-800); }

.mock-btn { margin-top: 2px; }
.wx-btn { margin-top: 14px; display: flex; align-items: center; justify-content: center; gap: 8px; background: #07a856 !important; }
.wx-btn:hover:not(:disabled) { background: #068f49 !important; }

.err {
  font-size: 13.5px;
  font-weight: 600;
  color: #a33a22;
  background: var(--red-50);
  border-radius: 10px;
  padding: 8px 11px;
  line-height: 1.55;
}
.hint { font-size: 12.5px; line-height: 1.7; color: var(--muted); }
.legal-line { margin-top: 10px; font-size: 12.5px; color: var(--muted); text-align: center; }
.legal-line a { color: var(--green-700); font-weight: 600; text-decoration: underline; }
.admin-link { margin-top: 16px; padding-top: 12px; border-top: 1px dashed var(--line); font-size: 12.5px; color: var(--muted); text-align: center; }
.admin-link a { color: var(--green-700); font-weight: 600; }
</style>
