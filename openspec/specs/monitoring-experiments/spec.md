# monitoring-experiments Specification

## Purpose
使家庭绿植实拍序列与受控样本上的算法比较可以在同一环境复现，并明确区分有标注的分割误差、稳定性和缺少同期事件记录时可观察到的规则分歧。

## Requirements

### Requirement: 可复现的本地回放
系统 SHALL 提供离线实验以固定输入比较两种分割方法和两种分级规则。

#### Scenario: 重放既有实拍
- **WHEN** 给定冻结的薄荷及绿萝照片与标注
- **THEN** 输出逐图结果、质检状态及两种分级的差异，报告说明验证边界。
