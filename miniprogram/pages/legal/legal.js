const api = require("../../utils/api.js");
const app = getApp();

Page({
  data: {
    loading: true,
    docs: [], // 文档列表：{ type, title, version, updatedText, summary }
    doc: null, // 当前查看的文档：{ type, title, version, updatedText, sections, contact }
    contact: "",
    consentBusy: false
  },

  onLoad(options) {
    const type = options && options.type;
    if (type) {
      this.loadDoc(type);
    } else {
      this.loadList();
    }
  },

  loadList() {
    api
      .get("/api/legal/docs")
      .then((data) => {
        this.setData({
          loading: false,
          contact: data.contact || "",
          docs: (data.docs || []).map((d) =>
            // 字段名兼容 updatedAt / updated_at（以方案文档为准，两种都识别）
            Object.assign({}, d, { updatedText: app.formatDate(d.updatedAt || d.updated_at || "") })
          )
        });
      })
      .catch(() => this.setData({ loading: false }));
  },

  loadDoc(type) {
    this.setData({ loading: true });
    api
      .get("/api/legal/docs/" + type)
      .then((d) => {
        const doc = Object.assign({}, d, {
          updatedText: app.formatDate(d.updatedAt || d.updated_at || "")
        });
        this.setData({ loading: false, doc: doc, contact: doc.contact || this.data.contact });
        wx.setNavigationBarTitle({ title: doc.title || "合规文档" });
      })
      .catch(() => this.setData({ loading: false }));
  },

  openDoc(e) {
    this.loadDoc(e.currentTarget.dataset.type);
  },

  backToList() {
    this.setData({ doc: null });
    wx.setNavigationBarTitle({ title: "合规文档" });
    if (!this.data.docs.length) this.loadList();
  },

  // 记录同意：三篇一起提交。请求体同时带 docTypes 与 doc_types，
  // 兼容后端两种字段命名（后端只读取其一，另一个会被忽略）。
  onConsent() {
    if (this.data.consentBusy) return;
    this.setData({ consentBusy: true });
    const types = ["terms", "privacy", "minor"];
    api
      .post("/api/legal/consent", { docTypes: types, doc_types: types })
      .then(() => {
        wx.showToast({ title: "已记录同意", icon: "success" });
        setTimeout(() => {
          wx.navigateBack({
            fail: () => wx.reLaunch({ url: "/pages/home/home" })
          });
        }, 900);
      })
      .catch(() => this.setData({ consentBusy: false }));
  }
});
