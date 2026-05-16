---
name: matching-plan-skill
description: 基于情绪+权重+偏好，从 mock 商家库匹配最优的"餐厅+活动"组合方案，支持单方案或三方案对比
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
      - strategy-weight-skill
    additional_entry: run_three_plans
---

# Matching Plan Skill

## 何时使用

在 emotion + weights + time_info 都已确定时，调用本 Skill 从 mock 商家库匹配组合方案。
支持两种调用形式：
- `run()` - 单方案匹配（用于微调后的重新计算）
- `run_three_plans()` - 同时生成"最佳体验/最省钱/最轻松"三方案对比

## 输入

| 字段 | 类型 | 含义 |
|---|---|---|
| `weights` | dict | strategy-weight-skill 的输出 |
| `emotion` | dict | emotion-context-skill 的输出 |
| `time_info` | dict | 时间范围 {scope, start_hour, end_hour, periods, specific_date?} |
| `adjustment` (optional) | string | 微调指令 |
| `preferences` (optional) | dict | 用户在偏好墙显式选择的口味/预算/氛围/忌口 |

## 输出

返回 plan dict，含：
- `restaurant` - 推荐餐厅完整对象
- `activity` - 推荐活动完整对象（如有 schedule 字段则只附带目标日期的场次）
- `recommended_dishes` - 推荐菜品列表
- `timeline` - 完整时间轴
- `total_price` / `total_distance` / `combo_score`
- `alt_restaurants` / `alt_activities` - 各 5 个备选（供前端多选切换）

三方案模式额外返回：strategy_name / strategy_emoji / strategy_desc / strategy_color / weights_used

## 算法

1. **硬过滤**：人数 / 营业时段 / 预算 / 黑名单品类
2. **软偏好扩展**：用户明确品类用相关 category 自动扩展（如"演唱会"→ 演唱会/Live House/话剧/脱口秀/电影）
3. **加权评分**：按 weights 计算每个 item 的综合分，叠加 mood 加成
4. **强制保留偏好品类**：明确想要的品类强制塞入 top 候选池
5. **束搜索组合**：在候选餐厅 × 活动里搜索价格、距离合法的最优组合（远途品类放宽距离限制到 10km）
6. **三方案互斥**：方案间的活动 id + category + 餐厅 id + category 全部互斥，确保 3 方案差异化

## 数据来源

- `data/mock_restaurants.json` - 34 家虚构餐厅
- `data/mock_activities.json` - 69 个虚构活动 / 49 个品类
- 严格符合赛题第 3 条：仅使用 mock 数据

## 安全规则

- 不调用外部 API，纯本地计算
- 不向用户透露 mock 数据来源以外的信息
- 不存储任何用户行为

## 实现入口

[`skill.py`](./skill.py) - 暴露 `run()`、`run_three_plans()` 与 `SKILL_META`。
