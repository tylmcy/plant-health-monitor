# 单机生产部署基础

当前提供 Linux 单机配置模板。实际云端安装需要服务器、域名和 TLS 证书。数据库按 environment.example 使用 MySQL 26.10.0（也可用 SQLite），请求限流使用本机 Redis。

## 安装步骤
1. 将仓库放到 /srv/plant-health-monitor，创建独立 plant 系统账号。创建 /var/lib/plant-monitor 并将所有权授予该账号。
2. 建立虚拟环境，安装 requirements-production.txt，执行 npm --prefix frontend ci 和 npm --prefix frontend run build。
3. 按 environment.example 创建 /etc/plant-monitor.env。密钥使用至少 50 字符随机值，域名填写实际主机名，数据路径放持久目录。环境文件权限限制为 root 可读，systemd 负责传入进程。
4. 在相同生产环境变量下，以 plant 账号执行 migrate、collectstatic --noinput 和 check --deploy --fail-level WARNING。迁移已有数据前先备份。
5. 安装 plant-web.service、plant-remind.service、plant-remind.timer 到 /etc/systemd/system，执行 daemon-reload，再 enable --now plant-web.service plant-remind.timer。
6. 按 nginx.conf.example 填写实际域名和已有证书路径，执行 nginx -t 后重载。防火墙只开放所需管理端口及 80/443，8001 保持回环监听。
7. 从公网验证 HTTPS、登录、静态资源、就绪接口、提醒与限流来源。健康探针也受 IP 限流约束，监控建议每分钟一次。
8. 杀死 Web 主进程验证自动恢复，检查 timer 的执行日志，重启主机检查服务恢复。真实邮件仍须独立验证投递和重复发送边界。

## 硬性验收
运行 .venv/bin/python tools/verify_production.py。脚本使用临时数据库和动态端口，启动双进程 Gunicorn，任何断言失败均返回非零退出码。需已安装生产依赖并构建前端。脚本禁止以 python -O 执行。
- 四项配置逐个缺失时必须失败。
- Django 部署检查以 WARNING 为失败门槛。
- 真实 HTTP 检查就绪响应、首页和构建清单指向的 JS 内容。
- 明文请求必须返回指向 HTTPS 的 301。
- 单独业务测试检查数据库故障返回 503。
脚本以代理头模拟 TLS 终止，真实证书和公网 TLS 需要第 7 步验收。systemd 和 Nginx 配置当前仅为模板，不能据此认定云端部署成功。

## 停止与回滚
先停用 reminder timer，再停止 Web 服务。发布前保留版本及数据库备份；数据库迁移回滚须先核查兼容性。仅切换源码无法保证数据迁移回滚成功。
