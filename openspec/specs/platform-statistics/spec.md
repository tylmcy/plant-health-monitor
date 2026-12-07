# platform-statistics Specification

## Purpose
帮助管理员核对平台预警统计的来源，按首次触发的拍摄日期查看事件，并从当前等级分布追溯到对应的植株档案，支持审核后的数据核查。

## Requirements

### Requirement: 平台统计明细
系统 SHALL 支持有权限的管理员从当前等级和期间新发事件数量进入对应分页明细。

#### Scenario: 选择日期
- **WHEN** 管理员选择起止日期相同的区间并打开预警明细
- **THEN** 明细包含本地该日首次触发的事件，当前等级分布保持全平台当前口径。

#### Scenario: 权限约束
- **WHEN** 会话缺少查看预警明细的权限
- **THEN** 服务端拒绝返回事件行。
