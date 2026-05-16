"""
OpenClaw 本地运行时 (Python 实现)
=================================
本模块基于 OpenClaw 开源框架的设计规范，
在 Python/Flask 环境下实现 OpenClaw 风格的 Agent 运行时。

参考规范：
- OpenClaw (https://github.com/steipete/openclaw)
- Anthropic AgentSkills 标准 (https://agentskills.io)

OpenClaw 核心抽象：
  Agent           - Agent 主类，编排 Skill 流水线
  SkillRegistry   - Skill 加载器，读取 skills/ 目录下的 SKILL.md 元数据
  Provider        - LLM 提供商抽象（DeepSeek/Claude/GPT）
  Skill           - 单个技能定义（含 SKILL.md + 实现代码）

用法示例：
    from openclaw import Agent
    agent = Agent.from_config("openclaw.json")
    reply = agent.dispatch(user_text="今晚两个人想看演唱会")
"""

from .agent import Agent
from .skill_registry import SkillRegistry, Skill
from .provider import Provider, DeepSeekProvider

__version__ = "1.0.0"
__all__ = ["Agent", "SkillRegistry", "Skill", "Provider", "DeepSeekProvider"]
