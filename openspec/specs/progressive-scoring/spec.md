# progressive-scoring Specification

## Purpose
允许用户在同一张已评估照片上核对逐项递进的候选分数，观察原来集中在满分和零分的情况是否缓解，并清楚辨认试算与现有报告及预警的关系。

## Requirements

### Requirement: 最新观测的平滑试算
系统 SHALL 提供候选评分及每项得分，采用与最近有效观测相同的原始指标和基线。

#### Scenario: 冠层变化超过旧封顶线
- **WHEN** 用户查看冠层下降超过旧封顶线的有效观测
- **THEN** 试算显示逐渐降低的非零分项，并标示试算用途。
