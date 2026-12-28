const api = require("../../utils/api.js");
const app = getApp();

Page({
  data: {
    user: null,
    avatarChar: "小",
    joinedText: "",
    membership: null,
    feedbackOpen: false,
    feedbackText: "",
    feedbackBusy: false
  },

  onShow() {
    // 用户信息（含改名后的最新值）
    api
      .get("/api/auth/me")
      .then((res) => {
        const user = res.user || {};
        app.setUser(user);
        this.setData({
          user: user,
          avatarChar: (user.username || "小").slice(0, 1),
          joinedText: user.createdAt ? "注册于 " + app.formatDate(user.createdAt) : ""
        });
      })
      .catch(() => {});
    // 会员状态：{ active, planName, startsAt, expiresAt, daysLeft, history }
    api
      .get("/api/membership/me")
      .then((m) => {
        if (m) m.expiresAtText = app.formatDate(m.expiresAt);
        this.setData({ membership: m });
      })
      .catch(() => {});
  },

  goMembership() {
    wx.navigateTo({ url: "/pages/membership/membership" });
  },

  goAccount() {
    wx.navigateTo({ url: "/pages/account/account" });
  },

  goLegal() {
    wx.navigateTo({ url: "/pages/legal/legal" });
  },

  toggleFeedback() {
    this.setData({ feedbackOpen: !this.data.feedbackOpen });
  },

  onFeedbackInput(e) {
    this.setData({ feedbackText: e.detail.value });
  },

  submitFeedback() {
    if (this.data.feedbackBusy) return;
    const content = (this.data.feedbackText || "").trim();
    if (content.length < 5 || content.length > 500) {
      wx.showToast({ title: "反馈内容需为 5–500 字", icon: "none" });
      return;
    }
    this.setData({ feedbackBusy: true });
    api
      .post("/api/feedback", { type: "other", content: content })
      .then(() => {
        wx.showToast({ title: "已提交，感谢反馈", icon: "success" });
        this.setData({ feedbackOpen: false, feedbackText: "", feedbackBusy: false });
      })
      .catch(() => this.setData({ feedbackBusy: false }));
  },

  logout() {
    wx.showModal({
      title: "退出登录",
      content: "确定退出当前账号？",
      confirmText: "退出",
      cancelText: "取消",
      success: (res) => {
        if (!res.confirm) return;
        // 注销会话尽力而为；无论接口是否成功都清掉本地凭据
        api.post("/api/auth/logout", {}, { silent: true }).catch(() => {});
        app.clearToken();
        wx.reLaunch({ url: "/pages/login/login" });
      }
    });
  }
});
