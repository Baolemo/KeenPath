const api = require("../../utils/api.js");
const app = getApp();

const MOCK_WXID_RE = /^[A-Za-z0-9_.-]{2,64}$/;

Page({
  data: {
    // loading：正在向 /api/auth/wechat/mini/config 检测登录方式
    mode: "loading", // "wechat" | "mock" | "loading"
    mockWxid: "",
    agreed: false,
    busy: false,
    error: ""
  },

  onLoad() {
    if (app.getToken()) {
      wx.reLaunch({ url: "/pages/home/home" });
      return;
    }
    // 公开接口：{ enabled, mock }。enabled=true 走 wx.login code；否则显示测试模式输入。
    api
      .get("/api/auth/wechat/mini/config", null, { silent: true })
      .then((cfg) => this.setData({ mode: cfg && cfg.enabled ? "wechat" : "mock" }))
      .catch(() => this.setData({ mode: "mock" }));
  },

  onAgreeChange(e) {
    this.setData({ agreed: e.detail.value.length > 0 });
  },

  openDoc(e) {
    wx.navigateTo({ url: "/pages/legal/legal?type=" + e.currentTarget.dataset.type });
  },

  onMockInput(e) {
    this.setData({ mockWxid: e.detail.value });
  },

  onWxLogin() {
    if (!this.requireAgreed()) return;
    wx.login({
      success: (res) => {
        if (res.code) {
          this.login({ code: res.code });
        } else {
          wx.showToast({ title: "微信登录失败，请重试", icon: "none" });
        }
      },
      fail: () => wx.showToast({ title: "微信登录失败，请重试", icon: "none" })
    });
  },

  submitMock() {
    if (!this.requireAgreed()) return;
    const wxid = (this.data.mockWxid || "").trim();
    if (!MOCK_WXID_RE.test(wxid)) {
      wx.showToast({ title: "模拟身份需为 2–64 位字母、数字或 _ . -", icon: "none" });
      return;
    }
    this.login({ mockWxid: wxid });
  },

  requireAgreed() {
    if (this.data.agreed) return true;
    wx.showToast({ title: "请先阅读并勾选同意", icon: "none" });
    return false;
  },

  login(payload) {
    if (this.data.busy) return;
    this.setData({ busy: true, error: "" });
    api
      .post("/api/auth/wechat/mini-login", payload, { silent: true })
      .then((res) => {
        app.setToken(res.token);
        app.setUser(res.user || null);
        wx.reLaunch({ url: "/pages/home/home" });
      })
      .catch((err) => {
        this.setData({ busy: false, error: (err && err.message) || "登录失败，请重试" });
      });
  }
});
