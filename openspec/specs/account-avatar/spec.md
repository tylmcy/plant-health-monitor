# account-avatar Specification

## Purpose
允许用户在账号设置管理自己的头像，并确保更换后能立即显示在本机导航入口，旧账号与已移除头像的账号仍可通过文字识别。

## Requirements

### Requirement: 管理本人头像
系统 SHALL 支持已登录用户上传、更换和移除头像，头像数据归于当前账号。

#### Scenario: 更换头像
- **WHEN** 用户保存支持的图像
- **THEN** 设置页和导航入口显示新头像，刷新后继续显示。
