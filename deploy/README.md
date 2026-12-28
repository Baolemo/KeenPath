# 小橘练习 · Linux 部署说明（deploy/）

本文描述把「小橘练习」后端（FastAPI + SQLite，托管学生端 H5 与管理后台）部署到一台 Linux 服务器，配合 Nginx + HTTPS 对外提供服务的步骤。

> **以下步骤按当前代码与目录结构编写，未在真实服务器上完整验证。** 首次部署请先在与生产同版本的测试机上演练一遍（含备份恢复），确认无误后再操作生产环境。上线前的合规核对见 `docs/合规核验清单.md`。

## 0. 前提

- 一台 Linux 服务器（建议 2 核 4G 起；Ubuntu 22.04 / Debian 12 为例，其他发行版替换包管理命令）。
- Python 3.12（`python3.12 --version`；Ubuntu 22.04 自带 3.10，需安装 3.12：`sudo apt install python3.12 python3.12-venv`，或使用带 3.12 的发行版/镜像）。
- 一个已解析到服务器 IP 的域名。**对外提供互联网服务前需完成 ICP 备案**（见 `docs/合规核验清单.md`）。
- 已准备好微信相关资质（网页登录 / 小程序 / 支付，按需），参数填入环境变量，不要写入代码仓库。

## 1. 创建用户与目录

```bash
sudo useradd -m -s /bin/bash xiaoju
sudo mkdir -p /opt/xiaoju /etc/xiaoju
sudo chown xiaoju:xiaoju /opt/xiaoju
```

## 2. 获取代码并安装依赖

```bash
# 方式一：git clone（推荐，便于升级回滚）
sudo -u xiaoju git clone <你的仓库地址> /opt/xiaoju

# 方式二：本地上传
# rsync -av --exclude node_modules --exclude .venv --exclude 后端/data ./ xiaoju@服务器:/opt/xiaoju/

cd /opt/xiaoju/后端/server
sudo -u xiaoju python3.12 -m venv .venv
sudo -u xiaoju .venv/bin/pip install -r requirements.txt
# 国内服务器下载慢可加镜像：
# sudo -u xiaoju .venv/bin/pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

# 全新库导入种子题库（新题一律「待审、未上架」）；已有库跳过
sudo -u xiaoju .venv/bin/python -m app.import_bank --dir seed
```

## 3. 环境变量

```bash
sudo cp /opt/xiaoju/deploy/xiaoju.env.example /etc/xiaoju/xiaoju.env
sudo nano /etc/xiaoju/xiaoju.env          # 按文件内注释逐项填写
sudo chown root:xiaoju /etc/xiaoju/xiaoju.env
sudo chmod 640 /etc/xiaoju/xiaoju.env     # 含密钥，收紧权限
```

生产必填项见环境变量文件内注释；其中 `XIAOJU_ENV=production` 会自动禁用模拟登录与测试支付。

## 4. systemd 服务

```bash
sudo cp /opt/xiaoju/deploy/xiaoju.service /etc/systemd/system/xiaoju.service
sudo systemctl daemon-reload
sudo systemctl enable --now xiaoju
sudo systemctl status xiaoju
```

日志：`journalctl -u xiaoju -f`（uvicorn 输出进 journald；历史按 journald 配置保留）。

## 5. Nginx + HTTPS

```bash
sudo apt install nginx
# 证书：以 Let's Encrypt 为例（先确认 80 端口可访问、域名已备案）
sudo apt install certbot python3-certbot-nginx
sudo certbot --nginx -d 你的域名        # 或手动申请后修改 nginx.conf.example 中的证书路径

sudo cp /opt/xiaoju/deploy/nginx.conf.example /etc/nginx/sites-available/xiaoju.conf
sudo nano /etc/nginx/sites-available/xiaoju.conf   # 替换 server_name 与证书路径
sudo ln -s /etc/nginx/sites-available/xiaoju.conf /etc/nginx/sites-enabled/
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl reload nginx
```

证书续期：certbot 通常已装 systemd timer；用 `sudo certbot renew --dry-run` 验证。

## 6. 备份 cron

```bash
sudo chmod 755 /opt/xiaoju/deploy/backup.sh
# 先手动执行一次，确认生成的备份文件可用：
sudo -u xiaoju /opt/xiaoju/deploy/backup.sh
ls -lh /opt/xiaoju/后端/data/backups/

# 安装 cron（xiaoju 用户）：每天 03:00 备份
sudo -u xiaoju crontab -e
# 加入一行：
0 3 * * * /opt/xiaoju/deploy/backup.sh >> /opt/xiaoju/后端/data/backups/backup.log 2>&1
```

恢复步骤（先在测试机演练）：停服 `sudo systemctl stop xiaoju` → 用备份覆盖 `XIAOJU_DB` 指向的数据库文件（保留权限属主）→ 起服 `sudo systemctl start xiaoju` → 健康检查。恢复会丢失备份之后的数据，操作前先备份当前库。

## 7. 日志

- 应用日志：`journalctl -u xiaoju`（按需调整 journald 的 `SystemMaxUse`）。
- 访问日志：Nginx 默认 `/var/log/nginx/access.log`；合规上如要求访问日志留存 ≥ 6 个月，调整 logrotate 的 `rotate` 与 `monthly/weekly` 配置（如 `weekly` + `rotate 26`）。
- 数据库操作与审核日志在业务库表内（`review_log`、`payment_events` 等），随数据库备份保留。

## 8. 升级与回滚

```bash
# 升级（先备份）
sudo -u xiaoju /opt/xiaoju/deploy/backup.sh
cd /opt/xiaoju && sudo -u xiaoju git pull
# 依赖有变化时：
sudo -u xiaoju /opt/xiaoju/后端/server/.venv/bin/pip install -r /opt/xiaoju/后端/server/requirements.txt
sudo systemctl restart xiaoju
```

- 数据库迁移在启动时由 `init_db()` 幂等执行（新增表/列/设置），不会删除或改写已有数据；跨版本升级前仍建议先在测试库演练。
- 学生端 H5 构建产物在 `web/dist`（随仓库提供）；如自行修改前端，在开发机 `cd web && npm run build` 后一并提交/上传。
- 回滚代码：`cd /opt/xiaoju && sudo -u xiaoju git checkout <上一版本 commit 或 tag>` → `sudo systemctl restart xiaoju`。回滚数据库用最近备份覆盖（会丢失之后的新数据，先演练）。

## 9. 健康检查

```bash
curl -fsS http://127.0.0.1:8000/api/health        # 期望 {"status":"ok"}
curl -fsS https://你的域名/api/health              # 走 Nginx + HTTPS
curl -fsS https://你的域名/api/auth/wechat/mini/config   # 小程序登录配置状态
```

再打开 `https://你的域名/admin` → 「合规与安全」视图，核对部署环境检查项（运行环境、微信参数、联系信息、HTTPS 回调域名、数据目录可写、备份目录等）。

## 10. 常见问题

- **502 Bad Gateway**：后端未启动或端口不对。`systemctl status xiaoju`、`journalctl -u xiaoju -n 50`；确认 `ExecStart` 的路径与 venv 一致。
- **限流把所有用户算成同一个 IP**：Nginx 反代后未设 `XIAOJU_TRUST_PROXY=1`，或 Nginx 未传 `X-Forwarded-For`（见 `nginx.conf.example`）。注意该值在生产必须为 `1`，且 Nginx 之外的直连端口不要对外开放。
- **数据库写入失败 / 目录不可写**：确认 `XIAOJU_DATA_DIR` 指向的目录属主为 `xiaoju` 且可写；`systemd` 单元的 `ReadWritePaths` 与实际目录一致。
- **中文路径**：本项目目录含中文（`后端/`）；确认文件系统为 UTF-8（Ubuntu/Debian 默认），systemd 单元已带 `Environment=PYTHONUTF8=1`。
- **登录一直 429**：管理端登录失败 5 次/15 分钟锁定（账号与 IP 双维度），等待锁定结束或在「合规与安全」视图解锁。
- **小程序连不上**：确认 `baseUrl` 为 https 域名、已在公众平台配置 request 合法域名、后端已配置 `WECHAT_MINI_APP_ID/SECRET`（未配置时生产返回 503）。

## 11. 上线前核对（Go / No-Go）

逐项确认后再对公众开放：

- [ ] `XIAOJU_ENV=production`（模拟登录与测试支付已自动禁用）
- [ ] 真实微信参数已配置（网页登录 / 小程序按需），HTTPS 回调域名与备案一致
- [ ] Nginx HTTPS 生效，HTTP 301 跳转 443
- [ ] 管理端已填写 `contact_info`（合规文档联系方式）
- [ ] `consent_enforced=1`（后端强制同意）
- [ ] 备份 cron 已生效并演练过恢复
- [ ] 真实微信支付已接入，或在管理端关闭会员功能（生产环境不能停留在「只能下单、无法支付」状态）
- [ ] 监控告警就位（至少：进程探活 + `/api/health` 拨测）

其余合规事项（ICP 备案、公安备案、小程序认证、支付签约、等保等）见 `docs/合规核验清单.md`，需运营方/法务人工确认，以平台与监管最新要求为准。
