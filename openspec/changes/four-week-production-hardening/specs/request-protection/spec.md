# Spec Delta

## MODIFIED Requirements

### Requirement: 共享 IP 请求额度
系统 SHALL 在业务逻辑前以可信客户端 IP 与账号组合检查共享令牌桶，并为登录等敏感操作附加账号级与来源级独立额度；限流状态 SHALL 在多进程间共享。

#### Scenario: 连续登录
- **WHEN** 同一来源对同一账号连续失败达到额度后继续提交请求
- **THEN** 返回 429 与 Retry-After，且不执行密码认证。

#### Scenario: 退避递增
- **WHEN** 同一来源与账号连续失败后继续请求
- **THEN** `Retry-After` 随失败次数递增，成功登录后清零。

#### Scenario: 换 IP 撞库
- **WHEN** 攻击者从多个来源尝试同一账号
- **THEN** 账号级额度仍会收紧，正确密码在冷却结束前不能绕过限制。

#### Scenario: 伪造转发头
- **WHEN** 直连来源提交 X-Forwarded-For
- **THEN** 使用网络连接的来源地址计算额度。

#### Scenario: 并发扣减
- **WHEN** 两个应用进程同时消费同一桶
- **THEN** 成功请求数不超过可用令牌，拒绝请求不扣除其他桶。
