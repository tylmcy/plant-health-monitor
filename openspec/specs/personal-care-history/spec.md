# personal-care-history Specification

## Purpose
让家庭用户在个人中心逐株回顾监测与养护的经过，按时间核对照片、首次预警及处置记录，并在保有原始观测时回到准确的报告核实证据。

## Requirements

### Requirement: 个人养护历史
系统 SHALL 提供按本人植物和记录类型回顾养护历史的入口。

#### Scenario: 复查一次处置
- **WHEN** 用户选择一株植物并筛选处置
- **THEN** 看到实际处置时间和内容，可打开关联观测报告。

#### Scenario: 证据已撤除
- **WHEN** 已保存的处置所关联影像被清理
- **THEN** 处置内容继续可读，并显示关联影像已移除。
