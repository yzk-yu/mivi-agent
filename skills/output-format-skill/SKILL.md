---
name: output-format-skill
description: 把结构化方案数据格式化成"小主"管家口吻的自然语言回复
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
    depends_on:
      - matching-plan-skill
---

# Output Format Skill

## 何时使用

在 `matching-plan-skill` 输出结构化方案后，调用本 Skill 把数据渲染成管家口吻的自然语言回复，用于聊天界面展示。

## 输入

| 字段 | 类型 | 含义 |
|---|---|---|
| `plan` | dict | matching-plan-skill 的输出方案 |
| `emotion` | dict | emotion-context-skill 的输出 |
| `weights` | dict | strategy-weight-skill 的输出 |
| `time_info` | dict | 时间范围 |

## 输出

返回 string，Markdown 风格中文回复。

## 语气规范

- **必须**用"小主"称呼用户
- **必须**用"觅"作为 AI 自称（不用"我"、"AI"、"助手"）
- **禁止**使用机器人式表达："我感受到"、"基于您的输入"、"经分析"等
- **倾向**有温度、有边界感的措辞，例如"小主，看您今天累成这样，觅就不让您折腾远了"
- 输出长度控制在 100 字以内

## 调度流程

1. 接收 plan/emotion/weights/time_info
2. 构造管家 prompt（含场景、推荐内容、当前情绪等上下文）
3. 调用 DeepSeek Provider 生成自然语言
4. 失败时回退到模板拼接
5. 返回字符串

## 安全规则

- LLM 调用不传送用户识别信息
- 不持久化 prompt 或回复

## 实现入口

[`skill.py`](./skill.py) - 暴露 `run(plan, emotion, weights, time_info) -> str` 与 `SKILL_META`。
