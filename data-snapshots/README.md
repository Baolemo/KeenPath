# 数据快照（data-snapshots/）

本目录保存**便于分享与复现**的数据库快照，用于在换机 / 演示 / 验收时恢复一份「看起来像真实使用过」的数据。

## 文件

| 文件 | 说明 |
| --- | --- |
| `xiaoju-20261228.zip` | 2026-12-28 19:45 的 29 张表快照，解压得到 `xiaoju.db`（SQLite） |

内容规模：题目 348、答题记录 89、错题 6、收藏 10、速记 78（共享速记按学科知识点）、练习会话 1、会员套餐 3（种子）、应用设置 9 项。

## 与真实库的差异（**已脱敏，不能登录**）

为避免把凭据公开，快照已做如下处理，学习数据与题库完整保留：

| 字段 / 表 | 处理方式 |
| --- | --- |
| `users.password_hash` | 全部置空 → 管理员与学生的旧密码不可用，**需要重新设置密码** |
| `users.phone` / `wechat_openid` / `wechat_unionid` / `mini_openid` / `avatar_url` | 全部置空，不含任何真实身份标识 |
| `sessions` | 清空（不含任何会话 token 哈希） |
| `wechat_states` / `wechat_tickets` | 清空（登录一次性凭据） |
| `auth_rate_limits` | 清空（登录失败锁定计数） |
| `user_consents` | 清空（同意记录重新产生） |

## 恢复方式

```powershell
# 1. 解压到 后端\data\xiaoju.db（先停掉占用 8000 的进程）
Expand-Archive -Path D:\初中\data-snapshots\xiaoju-20261228.zip -DestinationPath D:\初中\后端\data -Force

# 2. 给管理员设置一个新密码（密码哈希按项目现有规则生成）
cd D:\初中\后端\server
.venv\Scripts\python.exe -c "import sqlite3; from app.auth import hash_password; c=sqlite3.connect(r'D:\初中\后端\data\xiaoju.db'); c.execute('UPDATE users SET password_hash=?, updated_at=? WHERE id=2', (hash_password('Admin123456'), '2026-12-28T12:00:00Z')); c.commit(); print('ok')"

# 3. 重新启动后端
```

学生端在未配置微信参数时仍走「测试模式 · 模拟微信登录」，登录后即可看到快照里的学习记录。

## 为什么真实库不在仓库里

`后端/data/xiaoju.db` 由 `.gitignore` 排除（第 7 行 `后端/data/`）：它包含微信 openid、管理员手机号与密码哈希，仓库是**公开**仓库，提交原始库等于公开这些凭据。真实库与历次迁移备份保留在本地 `后端\data\` 与 `后端\data\backups\`（p2 / p3a / p3b 三份）。
