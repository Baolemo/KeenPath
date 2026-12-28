// wx.request 的 Promise 封装：
// - 自动拼接 baseUrl（app.globalData.baseUrl），已存 token 时附带 Authorization: Bearer <token>；
// - 2xx 返回 res.data；401 清 token 并回到登录页；其他非 2xx 用 wx.showToast 显示后端 detail。
// - options：{ silent: 不弹错误 toast（页面自行展示错误时用）, timeout, header }

function appInstance() {
  return getApp();
}

function buildQuery(params) {
  const parts = [];
  Object.keys(params).forEach((key) => {
    const value = params[key];
    if (value === undefined || value === null) return;
    parts.push(encodeURIComponent(key) + "=" + encodeURIComponent(value));
  });
  return parts.join("&");
}

function toLogin() {
  appInstance().clearToken();
  const pages = getCurrentPages();
  const current = pages.length ? pages[pages.length - 1].route : "";
  // 已在登录页时不再跳转，避免循环；reLaunch 清空页面栈，登录后不会退回到过期页面
  if (current !== "pages/login/login") {
    wx.reLaunch({ url: "/pages/login/login" });
  }
}

function fallbackMessage(statusCode) {
  if (statusCode === 403) return "没有权限执行该操作";
  if (statusCode === 404) return "资源不存在";
  if (statusCode === 429) return "操作过于频繁，请稍后再试";
  if (statusCode >= 500) return "服务暂时不可用，请稍后再试";
  return "请求失败（" + statusCode + "）";
}

function request(options) {
  const opts = options || {};
  const app = appInstance();
  const header = Object.assign({}, opts.header);
  const token = app ? app.getToken() : "";
  if (token) header.Authorization = "Bearer " + token;
  return new Promise((resolve, reject) => {
    wx.request({
      url: (app ? app.globalData.baseUrl : "") + opts.path,
      method: opts.method || "GET",
      data: opts.data,
      header: header,
      timeout: opts.timeout || 15000,
      success(res) {
        if (res.statusCode >= 200 && res.statusCode < 300) {
          resolve(res.data);
          return;
        }
        const detail =
          (res.data && (res.data.detail || res.data.message)) ||
          fallbackMessage(res.statusCode);
        if (res.statusCode === 401) toLogin();
        if (!opts.silent) {
          wx.showToast({ title: detail, icon: "none" });
        }
        reject(new Error(detail));
      },
      fail() {
        const detail = "网络异常，请检查网络或服务器地址";
        if (!opts.silent) {
          wx.showToast({ title: detail, icon: "none" });
        }
        reject(new Error(detail));
      }
    });
  });
}

function get(path, params, options) {
  const query = params ? "?" + buildQuery(params) : "";
  return request(Object.assign({}, options, { path: path + query, method: "GET" }));
}

function post(path, data, options) {
  return request(Object.assign({}, options, { path: path, method: "POST", data: data }));
}

module.exports = {
  request: request,
  get: get,
  post: post
};
