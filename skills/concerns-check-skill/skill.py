"""
Concerns Check Skill - OpenClaw 插件实现代码

功能：管家边界检查（预算/距离/时间/人数等温馨提醒）
此文件为 OpenClaw 规范要求的 skill 实现入口。
核心算法在项目根的 app.py::concerns_check_skill()。
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from app import concerns_check_skill as _impl


def run(emotion: dict, time_info: dict, plans: list) -> list:
    """
    OpenClaw Skill 标准入口。

    Args:
        emotion: emotion-context-skill 的输出
        time_info: 时间范围
        plans: matching-plan-skill 的三方案输出
    Returns:
        warnings 列表（按严重度排序）
    """
    return _impl(emotion, time_info, plans)


SKILL_META = {
    "name": "concerns-check-skill",
    "version": "1.0.0",
    "entry": run,
    "schema_doc": "SKILL.md",
}
