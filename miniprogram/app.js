// 小橘练习 · 微信小程序入口（原生骨架，未在微信开发者工具/真机验证，见 README.md）
const TOKEN_KEY = "xiaoju_token";
const USER_KEY = "xiaoju_user";

function pad(n) {
  return (n < 10 ? "0" : "") + n;
}

App({
  globalData: {
    // 后端地址：本地联调使用本机地址；真机预览与正式环境改为 https 域名，
    // 并在微信公众平台「开发设置 → 服务器域名」配置 request 合法域名。
    baseUrl: "http://127.0.0.1:8000"
  },

  // ---- 登录凭据（token 读写） ----
  getToken() {
    return wx.getStorageSync(TOKEN_KEY) || "";
  },
  setToken(token) {
    wx.setStorageSync(TOKEN_KEY, token || "");
  },
  clearToken() {
    wx.removeStorageSync(TOKEN_KEY);
    wx.removeStorageSync(USER_KEY);
  },

  // ---- 当前用户（仅用于页面展示；登录后存入，可在「我的」从 /api/auth/me 刷新） ----
  getUser() {
    return wx.getStorageSync(USER_KEY) || null;
  },
  setUser(user) {
    wx.setStorageSync(USER_KEY, user || null);
  },

  // ---- 展示辅助（后端时间为 ISO 字符串，金额为分） ----
  formatDateTime(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (isNaN(d.getTime())) return String(iso);
    return (
      d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate()) +
      " " + pad(d.getHours()) + ":" + pad(d.getMinutes())
    );
  },
  formatDate(iso) {
    return this.formatDateTime(iso).slice(0, 10);
  },
  // 分 → 元字符串：3900 → "39"，3990 → "39.9"
  money(cents) {
    const n = Number(cents || 0) / 100;
    return String(parseFloat(n.toFixed(2)));
  },
  gradeLabel(grade) {
    const labels = { 7: "七年级", 8: "八年级", 9: "九年级" };
    return labels[grade] || grade + " 年级";
  },
  // accuracy 为 0–1 小数：0.855 → "85.5%"
  percentText(acc) {
    const v = Math.round(Number(acc || 0) * 1000) / 10;
    return String(parseFloat(v.toFixed(1))) + "%";
  },
  durationText(seconds) {
    const s = Math.max(0, Math.floor(Number(seconds || 0)));
    const m = Math.floor(s / 60);
    const r = s % 60;
    return m > 0 ? m + " 分 " + pad(r) + " 秒" : r + " 秒";
  }
});
