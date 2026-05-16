---
name: concerns-check-skill
description: 管家式边界检查 - 在推荐方案上检测预算/距离/时间/人数等可能让用户不舒服的点，给出温馨提醒
version: 1.0.0
author: 觅 MIVI Team
license: MIT
runtime: python3
entry: skill.py:run
metadata:
  openclaw:
    category: local-life
    requires_provider: none
    no_destructive_action: true
    depends_on:
      - matching-plan-skill
---

# Concerns Check Skill

## 何时使用

在 `matching-plan-skill` 生成三方案后调用本 Skill，从"管家的边界感"角度检查推荐方案是否有让用户不舒服的点（预算超标 / 距离过远 / 结束太晚 / 人数不合等），生成"觅小语"温馨提示卡。

## 输入

| 字段 | 类型 | 含义 |
|---|---|---|
| `emotion` | dict | emotion-context-skill 的输出 |
| `time_info` | dict | 时间范围 |
| `plans` | list[dict] | matching-plan-skill 的三方案列表 |

## 输出

返回 list[dict]，每条 warning 含：

| 字段 | 类型 | 含义 |
|---|---|---|
| `type` | string | warning 类型：budget / distance / time_late / persons |
| `level` | string | 严重度：warn / gentle |
| `title` | string | 短标题（含 emoji） |
| `message` | string | 管家口吻完整消息 |
| `suggest_actions` | list[dict] | 推荐 action 按钮 [{label, type, value?}] |

按 level 优先级排序：warn 优先于 gentle。

## 检查规则

### 1. 预算 (warn)
触发：用户明确偏好品类（演唱会/话剧等）的最低门槛价 > 用户预算
建议：提议改预算到合适数额

### 2. 距离 (gentle / warn)
触发：推荐活动 distance_meters > 4000 米，且 context 中无"特意/专程/都行/随便"等远途意愿
建议：「没问题，能远途」/「换附近的」

### 3. 时间太晚 (gentle)
触发：预计结束时间 ≥ 23:00 且 mood 非 celebratory，且 context 中无"夜"字
建议：「玩到爽」/「换短的活动」

### 4. 人数不合 (warn)
- 推荐活动 min_persons > 用户人数 → "至少要 X 人"
- 推荐活动 max_persons < 用户人数 → "最多接待 Y 人"
- 用户明确品类（剧本杀/真人 CS/密室等）人数不够 → 主动告知

## 安全规则

- 纯本地规则计算，不调用外部 API
- 文案中不包含任何用户识别性信息

## 实现入口

[`skill.py`](./skill.py) - 暴露 `run(emotion, time_info, plans) -> list[dict]` 与 `SKILL_META`。

核心算法在项目根的 `app.py::concerns_check_skill()`。
