const api = require("../../utils/api.js");
const app = getApp();

Page({
  data: {
    loading: true,
    failed: false,
    result: null
  },

  onLoad(options) {
    const sessionId = options && options.sessionId;
    if (!sessionId) {
      this.setData({ loading: false, failed: true });
      return;
    }
    api
      .get("/api/practice/sessions/" + sessionId + "/result")
      .then((r) => {
        const wrongItems = (r.wrongItems || []).map((w) => {
          const choices = w.choices || [];
          const answer = choices.find((c) => c.id === w.answerOptionId);
          const chosen = choices.find((c) => c.id === w.chosenOptionId);
          return Object.assign({}, w, {
            answerText: answer ? answer.text : w.answerOptionId,
            chosenText: chosen ? chosen.text : w.chosenOptionId
          });
        });
        this.setData({
          loading: false,
          result: Object.assign({}, r, {
            accuracyText: app.percentText(r.accuracy),
            elapsedText: app.durationText(r.elapsedSeconds),
            gradeText: app.gradeLabel(r.grade),
            wrongItems: wrongItems
          })
        });
      })
      .catch(() => this.setData({ loading: false, failed: true }));
  },

  goHome() {
    wx.reLaunch({ url: "/pages/home/home" });
  }
});
