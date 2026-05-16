"""
Matching Plan Skill - OpenClaw 插件实现代码

功能：基于情绪+权重+偏好，从 mock 商家库匹配最优"餐厅+活动"组合。
核心算法（束搜索 + 加权评分）实现在项目根 app.py。
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from app import matching_plan_skill as _impl
from app import generate_three_plans as _three


def run(weights: dict, emotion: dict, time_info: dict, adjustment: str = None) -> dict:
    """
    Args:
        weights: strategy-weight-skill 的输出
        emotion: emotion-context-skill 的输出
        time_info: {scope, start_hour, end_hour, periods}
        adjustment: 可选微调指令
    Returns:
        plan dict（restaurant/activity/recommended_dishes/timeline/alt_*）
    """
    return _impl(weights, emotion, time_info, adjustment)


def run_three_plans(emotion: dict, time_info: dict, preferences: dict = None) -> list:
    """
    生成 3 个不同策略的方案（最佳/最省/最轻松），用于前端三卡片对比。
    """
    return _three(emotion, time_info, preferences)


SKILL_META = {
    "name": "matching-plan-skill",
    "version": "1.0.0",
    "entry": run,
    "entry_three": run_three_plans,
    "schema_doc": "SKILL.md",
}
