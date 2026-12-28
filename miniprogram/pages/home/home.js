const api = require("../../utils/api.js");
const app = getApp();

Page({
  data: {
    loading: true,
    username: "",
    todayText: "",
    totalsText: "",
    activeSession: null,
    suggestion: null,
    grades: [],
    totalPublished: 0
  },

  onShow() {
    this.refresh();
  },

  onPullDownRefresh() {
    this.refresh(() => wx.stopPullDownRefresh());
  },

  refresh(done) {
    Promise.all([api.get("/api/home"), api.get("/api/meta")])
      .then((results) => {
        const homeData = results[0] || {};
        const meta = results[1] || {};
        const user = app.getUser() || {};
        const overview = homeData.overview || {};
        const active = homeData.activeSession;
        if (active) {
          active.label = app.gradeLabel(active.grade) + " · " + active.subject;
        }
        const suggestion = homeData.suggestion;
        if (suggestion) {
          suggestion.label = app.gradeLabel(suggestion.grade) + " · " + suggestion.subject;
        }
        const grades = (meta.grades || []).map((g) => ({
          grade: g.grade,
          label: app.gradeLabel(g.grade),
          subjects: g.subjects || []
        }));
        this.setData({
          loading: false,
          username: user.username || "",
          todayText: "今日已答 " + (overview.today ? overview.today.attempts : 0) + " 题",
          totalsText:
            "累计 " + (overview.totals ? overview.totals.attempts : 0) +
            " 题 · 正确率 " + app.percentText(overview.totals ? overview.totals.accuracy : 0),
          activeSession: active || null,
          suggestion: suggestion || null,
          grades: grades,
          totalPublished: meta.totalPublished || 0
        });
        if (done) done();
      })
      .catch(() => {
        this.setData({ loading: false });
        if (done) done();
      });
  },

  goProfile() {
    wx.navigateTo({ url: "/pages/profile/profile" });
  },

  goPractice(e) {
    const grade = e.currentTarget.dataset.grade;
    const subject = e.currentTarget.dataset.subject;
    wx.navigateTo({
      url: "/pages/practice/practice?grade=" + grade + "&subject=" + encodeURIComponent(subject)
    });
  },

  resumePractice() {
    const s = this.data.activeSession;
    if (s) wx.navigateTo({ url: "/pages/practice/practice?sessionId=" + s.id });
  },

  goSuggestion() {
    const s = this.data.suggestion;
    if (!s) return;
    wx.navigateTo({
      url: "/pages/practice/practice?grade=" + s.grade + "&subject=" + encodeURIComponent(s.subject)
    });
  }
});
