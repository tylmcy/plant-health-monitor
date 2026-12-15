# request-protection Specification

## Purpose
保护当前单机部署的动态入口和敏感请求，提供可信来源识别、跨进程共享限流和管理身份校验，让持续请求得到有恢复时间的反馈，同时保证普通用户无法通过伪造字段取得管理权限。

## Requirements

### Requirement: 共享 IP 请求额度
系统 SHALL 在业务逻辑前以可信客户端 IP 检查共享令牌桶，并为登录等敏感操作附加独立额度。

#### Scenario: 连续登录
- **WHEN** 同一 IP 耗尽登录令牌后继续提交请求
- **THEN** 返回 429 与重试时间，且不执行密码认证。

#### Scenario: 伪造转发头
- **WHEN** 直连来源提交 X-Forwarded-For
- **THEN** 使用网络连接的来源地址计算额度。

#### Scenario: 并发扣减
- **WHEN** 两个应用进程同时消费同一桶
- **THEN** 成功请求数不超过可用令牌，拒绝请求不扣除其他桶。

### Requirement: 管理入口身份保护
系统 SHALL 在管理 API 统一检查有效管理员身份，并在实际操作中继续检查模型权限。

#### Scenario: 伪造管理员
- **WHEN** 普通用户添加管理员字段或请求头后访问管理 API
- **THEN** 服务端拒绝访问。

### Requirement: 保护状态故障
系统 SHALL 在限流状态不可用时暂停写请求并提供可解释反馈。

#### Scenario: 状态库故障
- **WHEN** 限流数据库不可访问且收到写请求
- **THEN** 返回 503 和重试提示。
