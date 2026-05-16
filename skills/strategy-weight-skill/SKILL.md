---
name: strategy-weight-skill
description: 把 emotion-context-skill 输出的情绪向量转换成 5 维推荐权重，供匹配算法使用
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
      - emotion-context-skill
---

# Strategy Weight Skill

## 何时使用

在 `emotion-context-skill` 输出情绪向量后、`matching-plan-skill` 进行匹配前调用，把情绪映射成推荐算法所需的权重。

## 输入

| 字段 | 类型 | 含义 |
|---|---|---|
| `emotion` | dict | emotion-context-skill 的完整输出 |
| `adjustment` (optional) | string | 微调指令（"更省钱"/"更近"/"更轻松"/"更热闹"/"更快"） |

## 输出

返回 dict，5 维权重总和为 1.0：

| 字段 | 含义 |
|---|---|
| `price` | 价格敏感度（值越高越倾向便宜的） |
| `distance` | 距离敏感度（值越高越倾向近的） |
| `time` | 时间敏感度（值越高越倾向快的） |
| `comfort` | 舒适度权重 |
| `social` | 社交属性权重 |

## 调度流程

1. 读取 emotion 各维度
2. 按 mood/fatigue/budget_tight 等字段映射到 5 维权重
3. 若有 adjustment 参数，叠加偏移量
4. 归一化使总和 = 1.0
5. 返回 weights dict

## 安全规则

- 纯本地计算，不调用任何外部 API
- 不存储任何用户数据

## 实现入口

[`skill.py`](./skill.py) - 暴露 `run(emotion: dict, adjustment: str=None) -> dict` 与 `SKILL_META`。
