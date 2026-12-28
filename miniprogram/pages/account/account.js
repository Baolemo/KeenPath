const api = require("../../utils/api.js");
const app = getApp();

const DELETION_STATUS_TEXT = {
  pending: "注销申请处理中",
  cancelled: "已撤销",
  completed: "已注销"
};

Page({
  data: {
    loading: true,
    deletion: null, // { status, requestedAtText, scheduledAtText, reason }
    deletionStatusText: "",
    docs: [], // 当前版本文档的同意状态：{ type, title, version, agreed, agreedAtText }
    allAgreed: false,
    enforced: false,
    exportBusy: false,
    exportPath: ""
  },

  onShow() {
    this.refresh();
  },

  refresh() {
    api
      .get("/api/me/account")
      .then((d) => {
        this.setData({
          loading: false,
          deletion: d.deletion
            ? Object.assign({}, d.deletion, {
                requestedAtText: app.formatDateTime(d.deletion.requestedAt),
                scheduledAtText: app.formatDateTime(d.deletion.scheduledAt)
              })
            : null,
          deletionStatusText: d.deletion
            ? DELETION_STATUS_TEXT[d.deletion.status] || d.deletion.status
            : "",
          docs: (d.docs || []).map((doc) =>
            Object.assign({}, doc, { agreedAtText: app.formatDateTime(doc.agreedAt) })
          ),
          allAgreed: !!d.allAgreed,
          enforced: !!d.enforced
        });
      })
      .catch(() => this.setData({ loading: false }));
  },

  goLegal(e) {
    const type = e.currentTarget.dataset.type;
    wx.navigateTo({ url: "/pages/legal/legal?type=" + type });
  },

  // ---- 数据导出 ----
  onExport() {
    if (this.data.exportBusy) return;
    this.setData({ exportBusy: true });
    api
      .get("/api/me/export")
      .then((data) => {
        const text = typeof data === "string" ? data : JSON.stringify(data, null, 2);
        const filePath = wx.env.USER_DATA_PATH + "/xiaoju-export.json";
        wx.getFileSystemManager().writeFile({
          filePath: filePath,
          data: text,
          encoding: "utf8",
          success: () => {
            this.setData({ exportBusy: false, exportPath: filePath });
            wx.showToast({ title: "导出完成", icon: "success" });
          },
          fail: () => {
            this.setData({ exportBusy: false });
            wx.showToast({ title: "写入文件失败", icon: "none" });
          }
        });
      })
      .catch(() => this.setData({ exportBusy: false }));
  },

  // ---- 注销申请 ----
  onRequestDeletion() {
    wx.showModal({
      title: "申请注销账号",
      content:
        "提交后 7 天内可撤销；到期或管理员执行后，学习数据与同意记录将被删除，账号匿名化，订单与支付记录按法规保留。确认请输入「注销账号」。",
      editable: true,
      placeholderText: "输入：注销账号",
      confirmText: "下一步",
      cancelText: "再想想",
      success: (res) => {
        if (!res.confirm) return;
        if ((res.content || "").trim() !== "注销账号") {
          wx.showToast({ title: "输入不一致，未提交", icon: "none" });
          return;
        }
        this.askDeletionReason();
      }
    });
  },

  askDeletionReason() {
    wx.showModal({
      title: "注销原因（可选）",
      editable: true,
      placeholderText: "选填，不超过 200 字",
      confirmText: "提交申请",
      cancelText: "跳过",
      success: (res) => {
        // 「提交申请」带原因，「跳过」原因留空；两种都提交
        const reason = res.confirm ? (res.content || "").trim().slice(0, 200) : "";
        api
          .post("/api/me/deletion-request", { confirm: "注销账号", reason: reason })
          .then(() => {
            wx.showToast({ title: "申请已提交", icon: "success" });
            this.refresh();
          })
          .catch(() => {});
      }
    });
  },

  onCancelDeletion() {
    wx.showModal({
      title: "撤销注销申请",
      content: "撤销后账号恢复正常使用。确定撤销？",
      confirmText: "撤销申请",
      cancelText: "保留",
      success: (res) => {
        if (!res.confirm) return;
        api
          .post("/api/me/deletion-request/cancel")
          .then(() => {
            wx.showToast({ title: "已撤销", icon: "success" });
            this.refresh();
          })
          .catch(() => {});
      }
    });
  }
});
