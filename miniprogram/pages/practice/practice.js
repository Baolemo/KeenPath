const api = require("../../utils/api.js");

Page({
  data: {
    loading: true,
    session: null,
    question: null,
    index: 0,
    total: 0,
    answered: false, // 当前题在本次访问中已提交
    selectedId: "",
    answerResult: null,
    answerText: "",
    nextIsLast: false,
    submitting: false
  },

  onLoad(options) {
    this.options = options || {};
    this.bootstrap();
  },

  bootstrap() {
    const o = this.options;
    if (o.sessionId) {
      // 从首页「继续练习」进入：恢复已有会话
      api
        .get("/api/practice/sessions/" + o.sessionId)
        .then((s) => this.applySession(s))
        .catch(() => this.setData({ loading: false }));
    } else if (o.grade && o.subject) {
      api
        .post("/api/practice/sessions", { grade: Number(o.grade), subject: o.subject, count: 5 })
        .then((s) => this.applySession(s))
        .catch(() => this.setData({ loading: false }));
    } else {
      wx.showToast({ title: "缺少练习参数", icon: "none" });
      setTimeout(() => wx.navigateBack({ fail: () => wx.reLaunch({ url: "/pages/home/home" }) }), 1200);
    }
  },

  applySession(session) {
    const questions = (session && session.questions) || [];
    const index = this.firstAnswerable(questions, -1);
    if (index < 0) {
      // 没有可作答的题目：直接看结果
      wx.redirectTo({ url: "/pages/result/result?sessionId=" + session.id });
      return;
    }
    this.setData({ loading: false, session: session, total: questions.length });
    this.showQuestion(index);
  },

  firstAnswerable(questions, from) {
    for (let i = from + 1; i < questions.length; i++) {
      if (!questions[i].answered && questions[i].available !== false) return i;
    }
    return -1;
  },

  showQuestion(index) {
    const q = this.data.session.questions[index];
    this.setData({
      index: index,
      question: q,
      answered: false,
      selectedId: "",
      answerResult: null,
      answerText: "",
      nextIsLast: this.firstAnswerable(this.data.session.questions, index) < 0
    });
  },

  onChoice(e) {
    if (this.data.answered || this.data.submitting) return;
    const session = this.data.session;
    const q = this.data.question;
    if (!q.available) {
      wx.showToast({ title: "该题目已下架或改版，无法作答", icon: "none" });
      return;
    }
    const optionId = e.currentTarget.dataset.id;
    this.setData({ submitting: true });
    api
      .post("/api/practice/sessions/" + session.id + "/answers", { seq: q.seq, optionId: optionId })
      .then((res) => {
        const questions = session.questions;
        questions[this.data.index].answered = true;
        const answerChoice = (q.choices || []).find((c) => c.id === res.answerOptionId);
        this.setData({
          submitting: false,
          answered: true,
          selectedId: optionId,
          session: Object.assign({}, session, {
            questions: questions,
            answered: res.progress ? res.progress.answered : session.answered + 1
          }),
          answerResult: res,
          answerText: answerChoice ? answerChoice.text : res.answerOptionId,
          nextIsLast: this.firstAnswerable(questions, this.data.index) < 0
        });
      })
      .catch(() => this.setData({ submitting: false }));
  },

  onNext() {
    const next = this.firstAnswerable(this.data.session.questions, this.data.index);
    if (next >= 0) {
      this.showQuestion(next);
    } else {
      wx.redirectTo({ url: "/pages/result/result?sessionId=" + this.data.session.id });
    }
  }
});
