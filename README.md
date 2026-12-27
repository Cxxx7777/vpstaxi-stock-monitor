# VPS.Taxi 洛杉矶 Premium 补货监控（GitHub Actions 云端版）

自动监控 [VPS.Taxi 洛杉矶 Premium](https://my.vps.taxi/order/main/packages/vps/?group_id=4) 的 **LA 512M（$3.00/月）** 和 **LA 1G（$5.00/月）** 库存状态。

* **零第三方依赖**：纯 Python 3 标准库，单次运行仅需 2~3 秒。
* **防重复刷屏**：自动将上次库存状态保存在 `state.json`（仅状态变化时才会提交），从“售罄 → 有货”时发邮件；若之后再次售罄并重新补货，会再次提醒。
* **直达下单链接**：邮件正文直接附上对应套餐的购买链接与剩余台数。

---

## 快速部署步骤（3 分钟搞定）

### 1. 创建 GitHub 仓库并推送本项目
建议创建一个 **Public（公开）仓库**（所有邮箱密码/授权码都存在 GitHub Secrets 里，不会暴露在代码中）：
* **Public 仓库**：GitHub Actions 免费额度**无上限**，默认每 5 分钟检查一次（`*/5 * * * *`）完全免费。
* **Private 仓库**：免费账号每月 2,000 分钟（每次运行按最低 1 分钟计费），如果用私有仓库，请将 `.github/workflows/monitor.yml` 里的 cron 改为 `*/30 * * * *`（每 30 分钟一次，约 1,440 分钟/月）。

```bash
git init
git add .
git commit -m "init: vpstaxi stock monitor"
git branch -M main
git remote add origin https://github.com/<你的用户名>/<你的仓库名>.git
git push -u origin main
```

### 2. 配置 GitHub Secrets（SMTP 发信信息）
进入仓库页面 → **Settings** → **Secrets and variables** → **Actions** → **New repository secret**，添加以下 4 个 Secret：

| Secret 名称 | 说明 | 示例 |
| :--- | :--- | :--- |
| `SMTP_HOST` | 发件邮箱 SMTP 服务器 | 见下表 |
| `SMTP_PORT` | SMTP 端口 | `465`（SSL）或 `587`（STARTTLS） |
| `SMTP_USER` | 发件人邮箱账号 | `yourname@qq.com` / `yourname@gmail.com` |
| `SMTP_PASS` | 邮箱**授权码 / 应用专用密码**（不是登录密码） | `xxxx xxxx xxxx xxxx` |

*(可选)* 如需自定义显示发件人可添加 `SMTP_FROM`（默认等同 `SMTP_USER`）；收件邮箱默认已设为 `cwx777777@outlook.com`，如需修改可在 **Variables** 中新增 `TO_EMAIL`。

#### 常见邮箱 SMTP 参数参考

| 邮箱 | `SMTP_HOST` | `SMTP_PORT` | `SMTP_PASS` 获取方式 |
| :--- | :--- | :--- | :--- |
| **QQ 邮箱** | `smtp.qq.com` | `465` | 网页版 QQ 邮箱 → 设置 → 账号 → 开启 POP3/SMTP → 生成授权码 |
| **163 邮箱** | `smtp.163.com` | `465` | 网页版 163 邮箱 → 设置 → POP3/SMTP/IMAP → 开启 SMTP → 新增授权密码 |
| **Gmail** | `smtp.gmail.com` | `465` 或 `587` | Google 账号 → 安全性 → 开启两步验证 → 生成「应用专用密码 (App Password)」 |

### 3. 发一封测试邮件确认跑通
1. 打开仓库的 **Actions** 标签页 → 左侧点击 **VPS.Taxi Stock Monitor**。
2. 点击右侧 **Run workflow**，勾选 **`发送一封测试邮件验证 SMTP 配置`**，点击运行。
3. 约十几秒后检查 `cwx777777@outlook.com`（留意垃圾箱，必要时将发件人加入白名单）。收到测试邮件即说明云端监控已完全就绪！

---

## 本地调试命令

```bash
# 运行单元测试
python test_monitor.py

# 仅拉取并打印当前库存（不发邮件、不改状态）
python monitor.py --dry-run
```
