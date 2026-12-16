# 植序

**基于时序视觉分析的家庭绿植健康监测系统**

记录植物照片和养护过程，通过轻量级图像处理观察叶片颜色、冠层变化与健康趋势，并在需要关注时提醒用户。系统提供家庭用户端和管理员工作台，核心图像分析在本地 CPU 上运行，无需第三方 API Key。

## 界面预览

截图来自独立演示数据库，植物影像和记录为合成示例。

### 绿植档案

查看植物评分、预警状态和养护任务。

![绿植档案页面](docs/screenshots/garden.png)

### 管理工作台

查看平台概览和预警等级分布，进入权限管理和数据管理。

![管理员工作台](docs/screenshots/admin.png)

### 统一登录

用户和管理员使用同一入口，系统依据账号权限显示相应工作区。

![登录页面](docs/screenshots/login.png)

## 功能概览

| 模块 | 功能 |
| --- | --- |
| 绿植档案 | 维护植物资料和健康基线，查看当前评分与状态 |
| 影像监测 | 上传照片、设置拍摄周期、查看历史原图 |
| 健康评估 | 提取黄化、褐变和冠层指标，展示与基线比较的评分明细 |
| 趋势分析 | 查看变化曲线、历史报告及不同日期照片对比 |
| 预警与养护 | 按规则提醒，记录异常处置、日常养护和复测 |
| 个人中心 | 查看养护记录和消息，管理账号、密码与头像 |
| 后台管理 | 管理用户与角色、审核影像、查看平台统计 |

## 技术栈

前端使用 Vue 3、TypeScript、Vite 和 ECharts，后端使用 Django、SQLite 和 OpenCV。测试使用 Django 测试框架和 Playwright，需求与变更通过 OpenSpec 管理。

## 本地运行

普通用户和管理员均从 [植序首页](http://127.0.0.1:8000/) 登录。普通用户进入绿植档案，管理员进入管理工作台。公开注册仅创建普通账号。服务运行期间每分钟检查到期提醒。管理员由本机操作者用 `.venv/bin/python manage.py createsuperuser` 创建，在 [管理后台](http://127.0.0.1:8000/admin/) 管理账户、角色、档案与影像。审核影像时，选中无效观测并执行审核清理操作。

用 Python 3.13 和 Node 22 安装：

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
npm --prefix frontend ci
npm --prefix frontend run build
.venv/bin/python manage.py migrate
.venv/bin/python manage.py serve 127.0.0.1:8000
```

## 试用一次完整观测

1. 建立档案，选择健康时期的照片，填写**实际拍摄时间**。在预览上拖动取景框，框住枝叶并排除土壤和花盆。
2. 上传同株较晚的一张照片，对照基线尽量保持光照、距离和角度一致。手机可选择 JPEG、PNG 或 WebP。
3. 在单次报告看基线、本次原图和标记图。黄色表示黄化区域，紫色表示褐变区域，表格列出各项比例和扣分。曝光、清晰度或取景检查失败时，保留旧评分并提供重拍入口。
4. 点击曲线节点回看当次报告。发生预警后填写处置记录，后续有效观测自动更新事件。更换基线会开启新的趋势分段。
5. 站内消息始终可用。如需邮件，在服务环境中设置 SMTP_HOST、SMTP_PORT、SMTP_TLS、SMTP_USER、SMTP_PASSWORD 和 SMTP_FROM，重启服务，在账号设置中保存邮箱并验证。测试使用内存邮件后端，真实送达需配置发件账户。

## 管理工作台

管理员从首页登录后直接看到获授权的工作区。超级管理员可从「权限管理 → 角色与权限」创建角色组并配置模型权限，从「用户账号 → 调整授权」分配账号身份、启停状态和角色组。账号资料页提供详细资料与变更历史。

「数据管理 → 监测档案」可按账号、植物或品种搜索，点击「查看影像」可追溯该株的监测照片。「审核撤除」要求核对原图并填写原因，会重算受影响的预警。「清理档案」进入有关联对象清单的删除确认页，按实际删除权限执行。

「管理工作台」按当前植物等级展示株数和占比，分母是全平台监测植物数。「统计」提供日期区间和明细查询。

## 管理员批量审核演示

管理员登录后打开 [影像审核列表](http://127.0.0.1:8000/admin/monitor/observation/)，可按植物名或所属用户名检索，并按拍摄日期、基线和等级筛选。勾选非基线影像，执行“审核撤除选中影像”，在确认页查看原图、核对档案并填写原因。提交后，“影像审核记录”保留审核人、观测编号、原因以及该株植物本批撤除前后的等级与事件数。在主界面打开“统计”，点击某一等级的植物数可核对具体档案。选择起止日期并点“查询期间”，有查看预警权限的管理员可从新发预警数进入事件明细。日期按北京时间的首次触发拍摄日计算，包含起止两天；等级分布始终反映当前状态。

## 验证与研究状态

完整回归包含 Django 接口测试和手机宽度的真实浏览器测试。本机使用 Chrome。首次准备测试环境时运行 `.venv/bin/pip install -r requirements-test.txt` 和 `npm --prefix frontend ci`。没有 Chrome 的测试环境可用 `.venv/bin/playwright install chromium` 安装浏览器并设置 `GARDEN_BROWSER_CHANNEL=chromium`。浏览器用例将当前页面编译到临时目录，与正在使用的数据库和前端构建分开。

```sh
GARDEN_TEST_DB="$(mktemp -d)/test.sqlite3" .venv/bin/python manage.py test
npm --prefix frontend run build
openspec validate --all --strict
```

## 数据库切换与迁移

本地默认使用 `db.sqlite3`。在项目根目录放置被 Git 忽略的 `.env`，写入 `DATABASE_URL=mysql://用户:密码@127.0.0.1:3306/库名`，Django 会自动读取并切换到 MySQL；也可以显式设置 `GARDEN_DB_ENGINE=mysql` 及 `GARDEN_DB_NAME`、`GARDEN_DB_USER`、`GARDEN_DB_PASSWORD`、`GARDEN_DB_HOST`、`GARDEN_DB_PORT`。MySQL 需要 `mysqlclient`（见 `requirements-production.txt`）和已加载的时区表。

新库先执行 `manage.py migrate`，再用下面的命令把现有 SQLite 业务数据复制过去；命令会校验行数、外键、影像哈希和自增主键，源库只读，重复导入需显式加 `--force`：

```sh
.venv/bin/python manage.py migrate_sqlite_to_mysql --yes
```

生产配置仍要求 `DJANGO_SECRET_KEY`、`DJANGO_ALLOWED_HOSTS`、`REDIS_URL`，数据库连接使用 `DATABASE_URL`（或 SQLite 的 `GARDEN_DB`）。

持续集成在 `.github/workflows/ci.yml`：`auth-matrix` 必跑鉴权、越权、审计、账号数据与 TOTP 用例；`regression` 跑 Django 全量测试（Chromium 浏览器）、前端构建和 OpenSpec 校验。仓库已将这两个 job 设为 `main` 的 Required checks，任一失败会阻止合并。

现有测试覆盖重复上传、历史补传、基线变更、暗图、评分明细、趋势与事件恢复、提醒去重、邮箱验证、审核及跨账号隔离。手机宽度浏览器已验证注册、建档、上传、报告、曲线渲染及处置记录。

项目已有实拍时序实验，预警召回率与误报率仍需独立标记数据验证。当前权重与颜色阈值为原型参数。尺度质检依据冠层占画面比例，无法区分所有取景变化与真实株形变化。

[研究设计](docs/designs/2026-12-05-绿植健康监测系统初步设计.md) · [OpenSpec 任务状态](openspec/changes/build-plant-monitor/tasks.md)

## 请求频率保护

本地默认启用 Redis 共享令牌桶，连接 `REDIS_URL`（默认 `redis://127.0.0.1:6379/0`）。
全局桶容量 120，每秒补充 2 个令牌；登录按「可信 IP + 账号」组合桶（5 次 / 30 秒）加账号慢速桶（10 次 / 小时），连续失败 5 次起进入 30 秒递增到 15 分钟的退避，成功登录后清零。
注册、上传、邮件与资料修改有单独额度。耗尽后返回 429 和 Retry-After，页面显示中文重试提示。

会话 Cookie 设置 HttpOnly、SameSite=Lax，生产配置强制 Secure；登录成功轮换 session key，注销立即失效，改密使其他会话失效。

所有应用进程共享同一 Redis；Redis 不可用时写请求返回 503 和 Retry-After，已授权读取继续。
直连模式忽略转发头。反向代理部署时只把实际可信代理网段填入 GARDEN_TRUSTED_PROXIES，
同时配置代理的来源头与源站防火墙。应用限流需配合云端防护和代理层请求体/连接限制。

专用测试运行 .venv/bin/python manage.py test monitor.test_ratelimit；需要本机 Redis 可用，测试使用第 15 号库并自动清空。
