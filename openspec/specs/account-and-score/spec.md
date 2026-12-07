# account-and-score Specification

## Purpose
让用户通过头像进入专门的账号设置，并从植物档案了解最新与历史评分如何根据各项指标、健康基线和实际扣分得到。

## Requirements

### Requirement: 账号入口与评分明细
系统 SHALL 通过头像进入账号设置，并在植物详情展示最新有效评分及各项实得分。

#### Scenario: 打开头像
- **WHEN** 登录用户点击头像
- **THEN** 打开资料与密码设置，个人中心提供养护记录。

#### Scenario: 切换观测
- **WHEN** 用户查看最新评分或打开历史报告
- **THEN** 各评估分别显示对应基线、实测值、扣分及总分。
