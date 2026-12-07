## Why

家庭拍摄条件不稳定，错误的低分和反复催促都可能增加养护者的负担。系统需提供可复查的视觉依据、明确的观察局限和可选行动。

## What Changes

按原始初步设计实现用户端六个模块和管理端；将有证据、可操作、尊重自主选择的反馈纳入上传、预警与复测流程。首版核心流程在无外部 API 密钥时可用。

## Capabilities

### New Capabilities

- `plant-monitoring`：单株基线、照片评估、时序预警、账号与平台管理。
上传质检与预警复测的交互纳入 plant-monitoring 验收。

### Modified Capabilities

无。

## Impact

新增 Vue 前端、Django 后端、私有影像存储、数据库与定时通知。原始范围以 [初步设计](../../../docs/designs/2026-12-05-绿植健康监测系统初步设计.md) 为准。
