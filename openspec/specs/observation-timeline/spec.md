# observation-timeline Specification

## Purpose
帮助养护者根据拍摄日期核对评分与叶色指标，并结合基线变更、待重拍和处置日期解释同一株植物的历史变化。

## Requirements

### Requirement: 指标时间轴
系统 SHALL 提供评分、黄化、褐变与冠层覆盖时间轴，并保留可查阅的观测事件。

#### Scenario: 筛选观测
- **WHEN** 用户选择指标和日期区间
- **THEN** 显示区间内数据及事件，基线更换后分段，点击可用影像记录打开其报告。

#### Scenario: 缺少有效数据
- **WHEN** 区间内没有可用评分，或有待重拍记录
- **THEN** 说明暂无有效数据或保留待重拍事件，待重拍日期不显示评分。
