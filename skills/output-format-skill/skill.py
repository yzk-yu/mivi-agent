"""
Output Format Skill - OpenClaw 插件实现代码

功能：把结构化方案渲染成「觅 MIVI 管家」自然语言回复。
核心算法实现在项目根 app.py。
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from app import output_format_skill as _impl


def run(plan: dict, emotion: dict, weights: dict, time_info: dict) -> str:
    """
    Args:
        plan: matching-plan-skill 的输出
        emotion / weights / time_info: 上游 skill 输出
    Returns:
        Markdown 风格中文回复字符串
    """
    return _impl(plan, emotion, weights, time_info)


SKILL_META = {
    "name": "output-format-skill",
    "version": "1.0.0",
    "entry": run,
    "schema_doc": "SKILL.md",
}
