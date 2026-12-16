# Tasks

四周按周推进；每周五必须能演示或回滚。每项完成时在编号下追加测试命令、结果和证据路径（统一放 `docs/validation/2026-12-11-四周生产化/`）。勾选表示实现与验证均通过，当前完成 1.1–1.5、1.7、2.1–2.2、2.4–2.6；其中 1.5 标记为待考虑删去，2.3 已忽略，其余未完成。

## 1. 第 1 周：可信结果与登录入口

- [x] 1.1 固定图像分析随机性。完成条件为 `monitor/vision.py:27` 的 `cv2.grabCut` 前固定随机种子（与 `docs/validation/阶段三/replay.py:36` 一致），同一文件字节、同一规则版本、同一基线连续分析 10 次得到完全相同的评分、等级和指标；并发 2 个请求仍一致。测试：新增 `monitor/test_scoring_stability.py`，对 10.3/10.4 各跑 10 次断言集合相等；记录修复前后极差。
  - 完成记录：`.venv/bin/python manage.py test monitor.test_scoring_stability` 3/3 通过（4.78s）；`manage.py test monitor` 46/46 通过（50.53s）。证据 [1.1-评分稳定性.md](docs/validation/2026-12-11-四周生产化/1.1-评分稳定性.md)。
- [x] 1.2 统一评分口径。完成条件为详情、趋势、报告和预警读取同一持久化评分；移除 `analysis_score` 作为第二套总分，平滑值只保留为标注“参考”的趋势辅助，不参与等级判定；存量观测用管理命令重算/回填。测试：同一观测在 API、页面、预警中的分数与等级一致；抽查 10 条回填记录；旧两个字段不再同时展示。
  - 完成记录：`manage.py test monitor` 48/48 通过（47.62s）；3 个口径/回填用例通过（0.44s）；浏览器用例 `test_care_task_to_followup` 通过（7.95s）；`rebuild_scores --dry-run` 与正式执行均为 82 条、0 条变化；抽查 10 条有评分记录，`score` 等于扣分合计校验，`reference` 独立为辅助值；`npm run build` 通过。证据 [1.2-统一评分口径.md](docs/validation/2026-12-11-四周生产化/1.2-统一评分口径.md)。
- [x] 1.3 登录额度改为账号 + IP。完成条件为 `monitor/ratelimit.py` 的登录 key 使用 `可信 IP + 账号` 组合，并增加账号级慢速桶；连续失败 5 次返回 429 + `Retry-After`，重试间隔随失败次数从 30 秒递增到 15 分钟，成功登录清零；冷却后正确密码可恢复；换 IP 不能无限撞库，也不能仅凭账号永久锁定他人。测试：同账号两 IP、同 IP 多账号、正确密码恢复、伪造 `X-Forwarded-For` 不绕过。
  - 完成记录：`.venv/bin/python manage.py test monitor.test_ratelimit -v 1` 12/12 通过（4.284s）；全量 `monitor` 56/56 通过（53.809s）。证据 [1.3-登录限流.md](docs/validation/2026-12-11-四周生产化/1.3-登录限流.md)。
- [x] 1.4 会话与注销加固。完成条件为 `HttpOnly`、`Secure`、`SameSite=Lax`，登录成功轮换 session，注销立即失效，改密使其他会话失效。测试：Cookie 属性、旧 session 重放、注销后访问、改密后旧会话失效。
  - 完成记录：新增 `monitor/test_sessions.py`，4/4 通过（0.906s）；全量 `monitor` 56/56 通过（53.809s）。证据 [1.4-会话加固.md](docs/validation/2026-12-11-四周生产化/1.4-会话加固.md)。
- [x] 1.5 管理员 TOTP（待考虑删去）。完成条件为 `is_staff` 登录在密码后要求 TOTP，首次绑定生成一次性恢复码；未绑定不能进入管理 API/页面；恢复码使用即失效；停用管理员后现有会话失效。测试：错误验证码、重放、恢复码、未绑定访问、普通用户访问。
  - 完成记录：新增 `monitor/test_totp.py` 7 项（1.754s）与 TOTP IP 限流用例（0.239s）；全量 `monitor` 64/64 通过（54.639s）；`manage.py migrate` 已应用 `monitor.0006_recoverycode` 与 `otp_totp` 迁移；证据 [1.5-管理员TOTP.md](docs/validation/2026-12-11-四周生产化/1.5-管理员TOTP.md)。
  - 2026-12-15 用户要求标记为待考虑删去；实现、迁移、测试与证据暂留，若确认删除再统一移除。
- [x] 1.7 第 1 周回归与证据。完成条件为现有 43 项测试加新增测试全绿；记录命令、耗时、失败修复；在证据目录写一页“同图 10 次结果 + 登录限流 + 2FA”记录。
  - 完成记录：全量 `monitor` 64/64 通过（55.038s）；`test_scoring_stability` 3/3（4.755s）、`test_ratelimit` 13/13（4.523s）、`test_totp` 7/7（1.764s）、`test_sessions` 4/4（0.899s）；全量日志无 Traceback/FAILED/ERROR；证据 [1.7-第1周回归与证据.md](docs/validation/2026-12-11-四周生产化/1.7-第1周回归与证据.md)。

## 2. 第 2 周：鉴权与数据边界

- [x] 2.1 建立对象级鉴权 helper。完成条件为新增 `monitor/access.py`，提供 `owned_plant`、`owned_shot`、`owned_alert`、`owned_action` 等统一查询；跨账号返回 404，管理员仅在显式权限下走独立查询；所有带资源 ID 的接口先过 helper。测试：helper 单元测试覆盖存在/不存在/他人资源/管理员。
  - 完成记录：新增 `monitor/access.py` 与 `monitor/test_access.py`；4 项 helper 测试通过（1.180s）；详情、养护、上传、趋势、预警处置、影像所有者路径改用 helper；全量 `monitor` 68/68 通过（57.653s）；证据 [2.1-对象级鉴权.md](docs/validation/2026-12-11-四周生产化/2.1-对象级鉴权.md)。
- [x] 2.2 修复并验证越权矩阵。完成条件为植物、观测、原图、报告、预警、处置、导出七类资源的 GET/POST/PATCH/DELETE 全部按归属校验；前端隐藏不作为后端放行理由；已删除资源返回 404。测试：新增 `monitor/test_authorization.py`，逐资源构造他人 ID、枚举 ID、已删除 ID；故意引入一个越权修复验证测试会失败。
  - 完成记录：新增 `monitor/test_authorization.py` 6 项通过（1.462s）；覆盖他人/枚举/已删除/未开放方法/管理员显式权限；临时移除 `owned_plant` 的 `owner=user` 后 10 项测试 5 项失败，恢复后全量 `monitor` 74/74 通过（58.883s）；证据 [2.2-越权矩阵.md](docs/validation/2026-12-11-四周生产化/2.2-越权矩阵.md)。独立报告（4.1）接口尚未实现，当前断言无入口，落地后需在矩阵中补测；导出 2.5 已落地并在同一用例中验证本人 GET 200、跨账号 404、POST 405。
- [ ] 2.3 管理入口网络边界（已忽略，不做；当前阶段不需要 Nginx/应用 allowlist 或公网 404 验收；原完成条件与场景不再执行）。
- [x] 2.4 审计日志。完成条件为登录成功/失败、2FA、角色变更、影像撤除、导出、账号删除写入只追加审计事件（actor、动作、对象、IP、时间、结果），保留 180 天；管理员可筛选；敏感字段脱敏；不提供修改/删除接口。测试：事件完整性、越权不可读、脱敏、删除账号后保留最小审计字段。
  - 完成记录：新增 `monitor/audit.py`、`AuditEvent` 模型与 `purge_audit` 命令；接入登录成功/失败、TOTP 绑定/登录/失败/恢复码、角色变更、影像撤除；管理员只读列表支持动作/结果/对象类型筛选，详情脱敏；`monitor/test_audit.py` 7 项通过（1.897s）；全量 `monitor` 81/81 通过（60.269s）。2.5 落地后已接入 `data_export`、`account_delete` 真实接口，并由 `monitor/test_account_data.py` 与浏览器用例覆盖成功/失败审计。证据 [2.4-审计日志.md](docs/validation/2026-12-11-四周生产化/2.4-审计日志.md)。
- [x] 2.5 账号数据导出与删除。完成条件为用户可导出自己的档案、观测、报告、处置（JSON + 影像清单），可二次确认删除账号；删除后会话失效、影像与关联清理、保留最小审计记录；跨账号导出拒绝。测试：导出内容归属、删除后不可登录、无孤儿文件、重复删除幂等。
  - 完成记录：新增 `GET /api/account/export` 与 `POST /api/account/delete`，账号设置增加导出按钮和删除二次确认；`monitor/test_account_data.py` 4 项（0.913s）与浏览器 `test_export_and_delete_account`（5.682s）通过；全量 `monitor` 86/86 通过（65.236s）；`manage.py check`、前端构建和 `openspec validate --all --strict`（22 项）通过。2.4 的导出/账号删除审计接入已补齐。证据 [2.5-账号数据导出与删除.md](docs/validation/2026-12-11-四周生产化/2.5-账号数据导出与删除.md)。
- [x] 2.6 鉴权回归进 CI。完成条件为 `.github/workflows/ci.yml` 运行 Django 全量、前端构建、OpenSpec 校验；鉴权矩阵为必跑项；用一次故意失败验证阻止合并，随后恢复并保留成功记录。
  - 完成记录：`.github/workflows/ci.yml` 分为鉴权矩阵与全量回归两个 job；本地鉴权矩阵 28 项通过，故意移除归属过滤后 5 项失败（退出码 1），恢复后 28 项通过；Django 全量 86 项通过（65.701s），前端构建和 OpenSpec（22 项）通过。GitHub 仓库已公开，`main` 已配置 Required checks（两个 job）、`strict=true`、`enforce_admins=true`；PR #1 上运行 `49475127779` 成功且可合并，故意破坏运行 `49475502198` 失败并使 `mergeStateStatus=BLOCKED`，恢复运行 `49475898695` 成功并回到 `CLEAN`。修复了鉴权 job 缺前端构建与登录后页面竞态（`frontend/src/App.vue` 的 `load()` 先等待数据再设置用户）。证据 [2.6-CI与鉴权回归.md](docs/validation/2026-12-11-四周生产化/2.6-CI与鉴权回归.md)。

## 3. 第 3 周：生产承载

- [x] 3.1 迁移 MySQL 26.10.0（本机 Homebrew 包版本 26.10.0.1，服务端 `SELECT VERSION()` 返回 26.10.0；已安装并运行）。完成条件为通过环境变量切换 MySQL（`GARDEN_DB_ENGINE=mysql`，连接参数走环境变量；Django 使用 `mysqlclient`），使用 `utf8mb4` 与 InnoDB；安装驱动并验证 MySQL 26.10.0 与 Django 5.2 的事务、唯一约束、JSON、外键和迁移行为；空库迁移和存量 SQLite 数据迁移均通过；去掉 SQLite 专用事务选项；全量回归在 MySQL 26.10.0 上通过；迁移脚本校验行数、外键、影像哈希与自增主键。测试：连接与驱动冒烟、克隆库演练、迁移失败重试、旧 SQLite 快照回滚。
  - 完成记录（2026-12-16）：`.env` 中 `DATABASE_URL` 连接真实 `127.0.0.1:3306/plant_monitor`，服务端 `SELECT VERSION()` 为 26.10.0；`mysqlclient 2.3.2` 已安装并写入生产依赖，时区表已加载（`CONVERT_TZ` 正常）。空库 `migrate` 通过；存量复制完成：`auth_user` 4、`monitor_plant` 3、`monitor_observation` 82、`monitor_photo` 82、`monitor_alert` 9、`monitor_notice` 11、`monitor_accountavatar` 1 等 21 张表；校验通过“21 张表行数一致，25 个外键无孤儿，82 张影像哈希一致，自增主键正常”。MySQL 26.10.0 隔离实例全量回归 86/86（65.807s），SQLite 86/86（65.029s）；真实 3306 迁移后 `rebuild_scores --dry-run` 82 条 0 变化。迁移重试：重复执行不带 `--force` 被拒绝，`--force` 成功覆盖并通过校验；SQLite 快照 `.tmp/db-before-mysql-3.1-20261216-122829.sqlite3` 可读（3 植株、82 观测、82 影像）。证据 [3.1-MySQL-26.10.0-兼容性预检.md](docs/validation/2026-12-11-四周生产化/3.1-MySQL-26.10.0-兼容性预检.md)。
- [x] 3.2 Redis 共享令牌桶。完成条件为登录、上传和敏感写接口使用 Redis Lua 原子扣减，多进程共享；Redis 不可用时写请求 503 + `Retry-After`，已授权读取继续；429 带重试时间。测试：两个 worker 并发耗尽同一桶、Redis 断连/恢复、容量与补充边界。
  - 完成记录（2026-12-16）：限流状态迁至本机 Redis 8.12.0，新增 `REDIS_URL`、Redis Lua 原子多桶、Redis 登录失败退避、`RateLimitUnavailable` 与写请求 503 降级；CI 两个 job 增加 Redis service，鉴权矩阵加入 `monitor.test_ratelimit`。`monitor.test_ratelimit` 14 项通过（4.605s，含双进程并发、Redis 断连/恢复）；SQLite 全量 87/87（64.633s），MySQL 26.10.0 隔离实例 87/87（66.264s）；`tools/verify_production.py` 通过；`openspec validate --all --strict` 22 项通过。证据 [3.2-Redis共享令牌桶.md](docs/validation/2026-12-11-四周生产化/3.2-Redis共享令牌桶.md)。
- [ ] 3.3 私有影像存储。完成条件为原图/缩略图从数据库 BLOB 迁到仓库外私有目录（S3 兼容留接口不实现），`Photo` 存相对路径 + sha256；Nginx 禁止直连 `/media/`，仅授权接口可读；上传时重编码剥离 EXIF；删除与备份一致。测试：跨账号直链、迁移后哈希、EXIF 清除、删除后文件不可读。
- [ ] 3.4 独立任务执行。完成条件为分析、提醒和账号删除清理进入 `Job` 表，`run_worker` 用 MySQL InnoDB 的 `select_for_update(skip_locked=True)` 领取任务；上传返回 202，前端轮询状态；worker 重启不丢已接受任务；重复投递幂等；失败重试有上限并进入死信。测试：进程退出、队列满、重复任务、超时、重试。
- [ ] 3.5 备份、健康检查与监控。完成条件为每日 `mysqldump --single-transaction --routines --triggers --hex-blob` + 影像目录备份，独立环境恢复成功（RPO 24h、RTO 2h）；`/healthz` 检查 DB/Redis/磁盘；错误、429、队列积压、备份失败可查询并告警。测试：恢复演练、健康检查故障注入、告警接收端。
- [ ] 3.6 负载与故障演练。完成条件为 20 会话、5 rps、10 分钟读压测，p95 < 1s、5xx < 1%；上传/分析并发有界，429 单独统计；记录机器规格、数据规模、图片尺寸。测试：切断 Redis、MySQL、影像目录分别检查降级与恢复。
- [ ] 3.7 部署与回滚。完成条件为全新克隆按文档部署 Gunicorn/Nginx/HTTPS/定时任务；回滚到上一版本；缺密钥启动失败、HTTPS 登录、静态/媒体访问通过。测试：部署脚本、`nginx -t`、回滚、健康检查。

## 4. 第 4 周：报告与发布

- [ ] 4.1 单株报告。完成条件为 `/plants/<id>/report` 打印友好 HTML，包含基线、评分曲线、黄化/褐变/冠层、预警与处置、关键影像；标注生成时间、规则版本、数据范围；仅 owner 可访问，非 owner 404/403。测试：内容完整性、跨账号、空数据、影像缺失、100 条/20 张上限。
- [ ] 4.2 报告入口与状态。完成条件为详情页入口、生成/失败/截断提示、移动端可用；浏览器打印可另存 PDF；重复点击不重复生成。测试：入口、空数据、超限、打印样式。
- [ ] 4.3 发布与版本。完成条件为版本号、迁移、静态资源、健康检查、回滚脚本一并交付；全新环境按文档部署并回滚一次；旧版本数据可读。测试：发布脚本、回滚、版本核对。
- [ ] 4.4 四周验收。完成条件为注册→建档→上传→分析→趋势→预警→处置→报告全流程通过；安全清单（限流、2FA、越权、直链、审计、删除）逐项有证据；记录已知限制。测试：桌面与手机宽度、普通用户与管理员分别验收。
- [ ] 4.5 OpenSpec 归档。完成条件为 `openspec validate four-week-production-hardening --strict` 通过；任务勾选并附证据；spec delta 合并到 `openspec/specs/`；归档到 `openspec/changes/archive/`；更新 README 与部署文档。

## 5. 范围裁切（未完成时按此顺序砍）

- 先砍 S3 兼容和 Celery，保留本地私有目录 + DB 队列 + 单 worker。
- 再砍报告的服务端 PDF；保留打印视图，浏览器另存 PDF。
- 账号导出/删除可顺延到下一期；鉴权、2FA、备份、限流不砍。
- 不把四周拉成八周；未完成项写入新 change 的 proposal，不在本 change 里无限追加。
