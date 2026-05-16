"""
Emotion & Context Skill - OpenClaw 插件实现代码

功能：分析用户自然语言，提取情绪向量。
此文件为 OpenClaw 规范要求的 skill 实现入口。
核心算法实现在项目根的 app.py 中（统一管理 LLM 调用与共享工具）。
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from app import emotion_context_skill as _impl


def run(user_text: str) -> dict:
    """
    OpenClaw skill 标准入口。
    
    Args:
        user_text: 用户原始输入文本
    Returns:
        emotion 向量字典，schema 见 SKILL.md
    """
    return _impl(user_text)


# 供 OpenClaw 注册器发现的元数据
SKILL_META = {
    "name": "emotion-context-skill",
    "version": "1.0.0",
    "entry": run,
    "schema_doc": "SKILL.md",
}
