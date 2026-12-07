# observation-analysis Specification

## Purpose
让用户在工作台、单次评估、时序曲线和双日对照中使用一致的平滑评分，并通过两次观测的原始测量值理解变化方向与幅度。

## Requirements

### Requirement: 默认平滑分析与双日测量差
系统 SHALL 默认显示平滑评分，并继续提供原预警依据曲线。

#### Scenario: 比较有效观测
- **WHEN** 用户选择两次可用观测做双日对照
- **THEN** 系统按指标显示各自测量值及较晚减较早的百分点变化。
