# 小橘练习 · 微信小程序原生骨架（miniprogram/）

原生微信小程序（WXML / WXSS / JS / JSON），不依赖 npm，复用后端同一套 API（FastAPI，默认 `http://127.0.0.1:8000`）。

> **状态：未在微信开发者工具/真机验证。** 本骨架按 P3-B 方案与后端接口约定编写，逻辑以接口文档与后端实现为准；导入后需按「使用步骤」联调，再逐步替换占位配置。发现与实际接口不一致的地方，以后端为准修正。

## 使用步骤（需人工操作）

1. 打开微信开发者工具 →「导入项目」→ 选择本目录 `miniprogram/`，AppID 使用占位 `touristappid`（或自己的测试号 AppID）。
2. 在「详情 → 本地设置」勾选「不校验合法域名、web-view（业务域名）、TLS 版本以及 HTTPS 证书」，本地 `http://127.0.0.1` 联调必需。
3. 启动后端（见仓库根 README 的「快速启动」），保持 `app.js` 中 `globalData.baseUrl` 与后端地址一致；真机预览时改成电脑的局域网地址或 https 域名。
4. 真机 / 正式环境：把 `baseUrl` 改为正式 https 域名，并在微信公众平台「开发 → 开发管理 → 开发设置 → 服务器域名」把该域名配置为 **request 合法域名**（小程序要求 https）。域名需先完成 ICP 备案（见 `docs/合规核验清单.md`）。
5. 微信开发者工具导入后如提示缺 `ext.json` / 插件等，按提示忽略或补齐即可；本骨架未使用插件与自定义组件。

## 登录方式

- 小程序登录走 `POST /api/auth/wechat/mini-login`：
  - 后端配置了 `WECHAT_MINI_APP_ID` / `WECHAT_MINI_APP_SECRET` 时，页面用 `wx.login` 取 code 提交，后端调 `jscode2session` 换 openid（不保存 session_key）。
  - 未配置时（非生产环境）为测试模式：登录页显示「测试模式 · 输入模拟身份」，提交 `{ mockWxid }`，模拟身份规则为 2–64 位字母、数字或 `_ . -`，同一身份复用同一账号。
  - 生产环境未配置时该接口返回 503，小程序无法登录——上线前必须配置。
- 登录页需勾选同意《用户协议》与《隐私政策》才能登录；同意记录由「合规文档」页的「同意并继续」或后端强制同意开关配合完成。

## 页面与接口

| 页面 | 主要接口 |
|---|---|
| pages/login/login | `GET /api/auth/wechat/mini/config`、`POST /api/auth/wechat/mini-login` |
| pages/home/home | `GET /api/home`、`GET /api/meta` |
| pages/practice/practice | `POST /api/practice/sessions`、`GET /api/practice/sessions/{id}`、`POST /api/practice/sessions/{id}/answers` |
| pages/result/result | `GET /api/practice/sessions/{id}/result` |
| pages/profile/profile | `GET /api/auth/me`、`GET /api/membership/me`、`POST /api/feedback`、`POST /api/auth/logout` |
| pages/membership/membership | `GET /api/membership/plans`、`POST /api/membership/orders`、`GET /api/membership/orders`、`POST /api/membership/orders/{id}/mock-pay`、`.../cancel` |
| pages/legal/legal | `GET /api/legal/docs`、`GET /api/legal/docs/{type}`、`POST /api/legal/consent` |
| pages/account/account | `GET /api/me/account`、`GET /api/me/export`、`POST /api/me/deletion-request`、`POST /api/me/deletion-request/cancel` |

`utils/api.js` 统一封装 `wx.request`：自动拼接 `baseUrl` 与 `Authorization: Bearer <token>`；401 清 token 回登录页；非 2xx 用 toast 显示后端 `detail`（页面可传 `silent` 自行展示错误）。

## 边界与已知限制

- **不包含小程序支付**：`wx.requestPayment` 需要微信支付商户资质，未接入。会员页仅在后端为测试模式（`paymentMode = mock`）时提供「测试支付」（标注「测试模式 · 不会真实扣款」，生产环境后端会禁用该接口）；微信支付模式下只能创建待支付订单。
- 数据导出通过 `wx.request` 拉取 JSON 后写入 `wx.env.USER_DATA_PATH/xiaoju-export.json`，路径会显示在页面上；该目录为小程序沙箱，导出到手机本地其他位置需另行处理。
- 注销申请的确认输入使用 `wx.showModal` 的 `editable` 能力（基础库 ≥ 2.17.1）。
- `project.config.json` 的 `appid` 为占位 `touristappid`，正式使用需替换并完成小程序主体认证、类目资质等（见 `docs/合规核验清单.md`）。
- 界面为骨架样式（品牌色 #00795f / #ff9d2e / #f7faf8，与 H5 一致），未做完整视觉稿还原，也未做深色模式与无障碍适配。
