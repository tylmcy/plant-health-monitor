# 植序 · 家庭绿植健康监测

本地 Web 系统使用 Django、SQLite、Vue、ECharts 和 OpenCV。手机或电脑的浏览器负责交互，Python 后端在 CPU 上完成图像分析。核心流程无需第三方 API Key。

[1.0.0 本地发行与答辩演示](docs/releases/1.0.0/发布说明.md) · [作品集案例](docs/releases/1.0.0/案例.html) · [第三阶段研究报告](docs/validation/阶段三/实验报告.md)

## 在本机运行

当前工作区已安装依赖并完成构建与迁移。重新启动本地服务：

```sh
.venv/bin/python manage.py serve 127.0.0.1:8000
```

普通用户和管理员均从 [植序首页](http://127.0.0.1:8000/) 登录。普通用户进入绿植档案，管理员进入管理工作台。公开注册仅创建普通账号。服务运行期间每分钟检查到期提醒。管理员由本机操作者用 `.venv/bin/python manage.py createsuperuser` 创建，在 [管理后台](http://127.0.0.1:8000/admin/) 管理账户、角色、档案与影像。审核影像时，选中无效观测并执行审核清理操作。

在全新的工作区，用 Python 3.13 和 Node 22 安装：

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
5. 站内消息始终可用。如需邮件，在服务环境中设置 SMTP_HOST、SMTP_PORT、SMTP_TLS、SMTP_USER、SMTP_PASSWORD 和 SMTP_FROM，重启服务，在个人中心保存邮箱并验证。测试使用内存邮件后端，真实送达需配置发件账户。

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
openspec validate build-plant-monitor --strict
```

现有测试覆盖重复上传、历史补传、基线变更、暗图、评分明细、趋势与事件恢复、提醒去重、邮箱验证、审核及跨账号隔离。手机宽度浏览器已验证注册、建档、上传、报告、曲线渲染及处置记录。

研究验收仍需有拍摄日期、植株编号和人工标记的实拍序列，用来测量分割误差、相同状态重拍的分数波动、预警召回率与误报率。当前权重与颜色阈值为原型参数。尺度质检依据冠层占画面比例，无法区分所有取景变化与真实株形变化。

[研究设计](docs/designs/2026-12-05-绿植健康监测系统初步设计.md) · [OpenSpec 任务状态](openspec/changes/build-plant-monitor/tasks.md)
