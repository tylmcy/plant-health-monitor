# observation-comparison Specification

## Purpose

帮助养护者在同株档案中选择两个拍摄时间，核对原图、评分与报告，并识别跨基线或质检失败造成的比较限制。

## Requirements

### Requirement: 同株影像对照
系统 SHALL 提供两个独立观测选择器，按先后顺序呈现同一株的两次拍摄并打开对应报告。

#### Scenario: 浏览两次观测
- **WHEN** 打开至少有两次拍摄的植物档案
- **THEN** 并列显示最近两次原图及拍摄时间，可改选其他记录并打开单次报告。

#### Scenario: 不可比较的评分
- **WHEN** 一侧缺少评分、基线不同或算法版本不同
- **THEN** 保留原图和各自状态，说明原因并隐藏分差。
