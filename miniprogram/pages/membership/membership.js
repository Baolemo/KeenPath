const api = require("../../utils/api.js");
const app = getApp();

const ORDER_STATUS_TEXT = {
  pending: "待支付",
  paid: "已支付",
  cancelled: "已取消",
  refunded: "已退款"
};

Page({
  data: {
    loading: true,
    enabled: true,
    // paymentMode：mock = 测试支付；wechat = 真实微信支付（未接入，仅可下单）
    paymentMode: "mock",
    plans: [],
    orders: []
  },

  onShow() {
    this.refresh();
  },

  refresh() {
    Promise.all([
      api.get("/api/membership/plans"),
      api.get("/api/membership/orders")
    ])
      .then((results) => {
        const plansData = results[0] || {};
        const orders = (results[1] || []).map((o) =>
          Object.assign({}, o, {
            statusText: ORDER_STATUS_TEXT[o.status] || o.status,
            createdAtText: app.formatDateTime(o.createdAt),
            amountText: app.money(o.amountCents)
          })
        );
        this.setData({
          loading: false,
          enabled: plansData.enabled !== false,
          paymentMode: plansData.paymentMode || "mock",
          plans: (plansData.plans || []).map((p) =>
            Object.assign({}, p, {
              priceText: app.money(p.priceCents),
              originalText: p.originalPriceCents > 0 ? app.money(p.originalPriceCents) : "",
              features: p.features || []
            })
          ),
          orders: orders
        });
      })
      .catch(() => this.setData({ loading: false }));
  },

  buy(e) {
    const planId = e.currentTarget.dataset.id;
    const plan = this.data.plans.find((p) => p.id === planId);
    if (!plan) return;
    const note = this.data.paymentMode === "mock" ? "（测试模式 · 不会真实扣款）" : "（微信支付待接入，先创建待支付订单）";
    wx.showModal({
      title: "确认开通",
      content: plan.name + " · " + plan.durationDays + " 天 · ¥" + plan.priceText + note,
      confirmText: "开通",
      cancelText: "取消",
      success: (res) => {
        if (!res.confirm) return;
        api
          .post("/api/membership/orders", { planId: planId })
          .then(() => {
            wx.showToast({ title: "下单成功", icon: "success" });
            this.refresh();
          })
          .catch(() => {});
      }
    });
  },

  mockPay(e) {
    const orderId = e.currentTarget.dataset.id;
    api
      .post("/api/membership/orders/" + orderId + "/mock-pay")
      .then(() => {
        wx.showToast({ title: "支付成功（测试）", icon: "success" });
        this.refresh();
      })
      .catch(() => {});
  },

  cancelOrder(e) {
    const orderId = e.currentTarget.dataset.id;
    wx.showModal({
      title: "取消订单",
      content: "确定取消该待支付订单？",
      confirmText: "取消订单",
      cancelText: "保留",
      success: (res) => {
        if (!res.confirm) return;
        api
          .post("/api/membership/orders/" + orderId + "/cancel")
          .then(() => {
            wx.showToast({ title: "订单已取消", icon: "success" });
            this.refresh();
          })
          .catch(() => {});
      }
    });
  }
});
