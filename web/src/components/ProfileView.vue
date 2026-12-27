<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import * as api from '../api'
import type { User } from '../api'

const props = defineProps<{ user: User }>()
const emit = defineEmits<{
  (e: 'updated', user: User): void
  (e: 'logout'): void
  (e: 'notify', text: string): void
}>()

const username = ref('')
const usernameBusy = ref(false)
const usernameErr = ref('')
/** 微信头像加载失败（如外链被网络拦截）时回退为用户名首字 */
const avatarBroken = ref(false)

const initial = computed(() => (props.user.username || '?').slice(0, 1))
const isAdmin = computed(() => props.user.role === 'admin')
const showAvatar = computed(() => !!props.user.avatarUrl && !avatarBroken.value)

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
</style>
