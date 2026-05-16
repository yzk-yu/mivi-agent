---
name: emotion-context-skill
description: 把用户的自然语言输入解析成 5 维情绪向量与场景信息，供下游 Skill 使用
version: 1.0.0
author: 觅 MIVI Team
license: MIT
runtime: python3
entry: skill.py:run
metadata:
  openclaw:
    category: local-life
    requires_provider: deepseek
    no_destructive_action: true
---

# Emotion Context Skill

## 何时使用

当用户**首次描述场景、心情、需求**时（例如"我今天累了想随便吃点"、"朋友 4 个人庆祝生日"、"今晚两个人想看演唱会"），调用本 Skill 解析自然语言，提取情绪向量与场景上下文。

## 输入

- `user_text` (string)：用户原始输入文本

## 输出

返回 dict，字段如下：

| 字段 | 类型 | 范围 | 含义 |
|---|---|---|---|
| `fatigue` | float | 0-1 | 疲劳程度（0 = 精力充沛，1 = 累瘫了） |
| `social` | float | 0-1 | 社交倾向（0 = 独处，1 = 派对沸腾） |
| `comfort_need` | float | 0-1 | 舒适需求（0 = 不在意环境，1 = 必须很舒服） |
| `budget_tight` | float | 0-1 | 省钱意愿（0 = 不差钱，1 = 必须省） |
| `in_hurry` | float | 0-1 | 时间紧迫感（0 = 慢悠悠，1 = 很赶） |
| `mood` | string | enum | 心情标签：tired/happy/celebratory/romantic/normal/stressed/social |
| `social_mode` | string | enum | 社交模式：solo/duo/group |
| `persons` | int | 1-99 | 人数 |
| `estimated_budget` | int | 元 | 单人预算 |
| `context_summary` | string | 自由 | 场景一句话概述 |
| `preferred_activity_types` | string[] | 自由 | 用户明确想要的活动品类 |

## 调度流程

1. 接收用户输入 `user_text`
2. 调用配置的 LLM Provider（DeepSeek），用结构化 prompt 抽取情绪向量
3. 解析 LLM 返回的 JSON
4. 失败时回退到关键词规则匹配（保底逻辑）
5. 返回 emotion dict

## 安全规则

- 本 Skill 不存储任何用户数据
- 仅当次会话使用 LLM 上下文，调用结束即焚
- 不向第三方系统发送任何识别性信息

## 实现入口

[`skill.py`](./skill.py) - 暴露 `run(user_text: str) -> dict` 与 `SKILL_META` 元数据。

核心算法在项目根的 `app.py::emotion_context_skill()`，本 Skill 文件作为 OpenClaw 兼容包装层。
