"""
Strategy Weight Skill - OpenClaw 插件实现代码

功能：把 emotion 向量转化为 5 维推荐权重。
核心算法实现在项目根 app.py。
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from app import strategy_weight_skill as _impl


def run(emotion: dict, adjustment: str = None) -> dict:
    """
    Args:
        emotion: emotion-context-skill 的输出向量
        adjustment: 可选微调指令（"更省钱"/"更近"/...）
    Returns:
        5 维权重 dict（price/distance/time/comfort/social, 总和=1.0）
    """
    return _impl(emotion, adjustment)


SKILL_META = {
    "name": "strategy-weight-skill",
    "version": "1.0.0",
    "entry": run,
    "schema_doc": "SKILL.md",
}
