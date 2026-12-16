## ADDED Requirements
### Requirement: 生产配置约束
生产配置 SHALL 显式要求密钥、允许域名及持久数据路径，启用 HTTPS 和安全 Cookie。

#### Scenario: 缺少配置
- **WHEN** 任一必需环境变量为空
- **THEN** 启动失败，不自动创建生产密钥。

### Requirement: 可验证的生产启动
系统 SHALL 通过真实 Gunicorn 进程验证页面、静态资源和就绪接口，并以非零退出码报告失败。

#### Scenario: 数据库故障
- **WHEN** 就绪探针无法连接数据库
- **THEN** 返回 503 且不暴露内部异常。
