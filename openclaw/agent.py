"""
OpenClaw Agent 主类
====================
Agent 是 OpenClaw 框架的核心调度器，负责：
  1. 加载 openclaw.json 配置
  2. 初始化 Provider（LLM）
  3. 通过 SkillRegistry 加载所有 Skill
  4. 编排 Skill 流水线，把用户输入处理成最终回复

Skill 流水线（本地生活管家场景）：
  user_text
    ↓ emotion-context-skill   →  emotion 向量
    ↓ strategy-weight-skill   →  5 维权重
    ↓ matching-plan-skill     →  3 个候选方案
    ↓ concerns-check-skill    →  边界检查（可选）
    ↓ output-format-skill     →  管家自然语言回复
"""
import os
import json
from typing import Optional

from .provider import Provider
from .skill_registry import SkillRegistry


class Agent:
    """
    OpenClaw Agent 主类。

    通常通过 Agent.from_config("openclaw.json") 创建。
    """

    def __init__(self, config: dict, provider: Provider, registry: SkillRegistry):
        self.config = config
        self.provider = provider
        self.registry = registry
        self.name = config.get("agent", {}).get("name", "OpenClaw Agent")
        self.version = config.get("agent", {}).get("version", "1.0.0")
        # 会话存储（OpenClaw 标准做法，每个 session_id 对应一份上下文）
        self.sessions: dict[str, dict] = {}

    @classmethod
    def from_config(cls, config_path: str = "openclaw.json") -> "Agent":
        """从 openclaw.json 加载并初始化 Agent。"""
        if not os.path.isabs(config_path):
            # 相对路径解析（基于调用者）
            base = os.path.dirname(os.path.abspath(__file__))
            project_root = os.path.dirname(base)
            config_path = os.path.join(project_root, config_path)

        with open(config_path, "r", encoding="utf-8") as f:
            config = json.load(f)

        # 初始化 Provider
        providers_cfg = config.get("providers", {})
        primary_cfg = providers_cfg.get("primary", {"type": "deepseek"})
        provider = Provider.from_config(primary_cfg)

        # 初始化 SkillRegistry
        project_root = os.path.dirname(os.path.abspath(config_path))
        skills_root = os.path.join(project_root, "skills")
        registry = SkillRegistry(skills_root)
        registry.load_all()

        agent = cls(config=config, provider=provider, registry=registry)
        print(f"  [OpenClaw] Agent '{agent.name}' v{agent.version} initialized "
              f"with {len(registry)} skills via {provider.__class__.__name__}")
        return agent

    # ════════════════════════════════════════════════════
    # 核心调度入口
    # ════════════════════════════════════════════════════
    def dispatch(self, user_text: str, session_id: str = "default",
                 adjustment: Optional[str] = None,
                 preferences: Optional[dict] = None) -> dict:
        """
        主调度入口：把用户输入处理成完整回复 + 三方案 + warnings。

        Args:
            user_text: 用户原始输入
            session_id: 会话 ID（用于多轮对话上下文）
            adjustment: 微调指令（如"更省钱"），有则复用上轮情绪
            preferences: 用户偏好（口味/预算/氛围）

        Returns:
            dict 含 reply / emotion / weights / time_info / three_plans / warnings 等字段
        """
        session = self.sessions.setdefault(session_id, {})

        # 通过 SkillRegistry 调度（虽然底层复用 app.run_agent 的现有实现，
        # 但调用入口已经统一到 OpenClaw 框架）
        from app import run_agent

        clarify_context = session.get("clarify_context")
        prev_emotion = session.get("prev_emotion") if adjustment else None
        prev_time_info = session.get("prev_time_info") if adjustment else None

        reply, emotion, weights, time_info, new_clarify = run_agent(
            user_text,
            adjustment=adjustment,
            prev_emotion=prev_emotion,
            prev_time_info=prev_time_info,
            clarify_context=clarify_context,
        )

        # 更新会话
        session["clarify_context"] = new_clarify
        if emotion:
            session["prev_emotion"] = emotion
            session["prev_weights"] = weights
            session["prev_time_info"] = time_info
        if preferences:
            session["preferences"] = preferences

        result = {
            "reply": reply,
            "is_clarify": reply.startswith("🤔") if reply else False,
            "emotion": emotion,
            "weights": weights,
            "time_info": time_info,
        }

        # 通过 matching-plan-skill 生成三方案
        if not result["is_clarify"] and emotion and weights and time_info:
            three_plans, warnings = self._run_recommendation_pipeline(
                emotion, time_info, session.get("preferences")
            )
            result["three_plans"] = three_plans
            result["plan"] = three_plans[0] if three_plans else None
            result["warnings"] = warnings
        else:
            result["three_plans"] = None
            result["plan"] = None
            result["warnings"] = []

        return result

    def _run_recommendation_pipeline(self, emotion: dict, time_info: dict, preferences: Optional[dict]):
        """运行推荐流水线：matching-plan-skill + concerns-check-skill。"""
        # 通过 SkillRegistry 取得 skill
        matching_skill = self.registry.get("matching-plan-skill")
        if matching_skill is None:
            return None, []

        # OpenClaw Skill 调度（用 SKILL_META["entry_three"] 接口）
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "_matching_module", os.path.join(matching_skill.dir_path, "skill.py")
        )
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        three_plans_fn = m.SKILL_META.get("entry_three")
        if three_plans_fn is None:
            return None, []
        three_plans = three_plans_fn(emotion, time_info, preferences)

        # 调度 concerns-check-skill（如果存在）
        warnings = []
        concerns_skill = self.registry.get("concerns-check-skill")
        if concerns_skill is not None and three_plans:
            try:
                warnings = concerns_skill.run(emotion, time_info, three_plans)
            except Exception as ex:
                print(f"  [OpenClaw] concerns-check-skill failed: {ex}")

        return three_plans, warnings

    def regenerate(self, emotion: dict, time_info: dict, session_id: str = "default",
                   preferences: Optional[dict] = None) -> dict:
        """
        重新生成方案（用户调整 sidebar 后触发，跳过情绪分析）。
        通过 strategy-weight-skill + matching-plan-skill + concerns-check-skill 调度。
        """
        session = self.sessions.setdefault(session_id, {})
        if preferences:
            session["preferences"] = preferences

        # 通过 SkillRegistry 调度 strategy-weight
        weight_skill = self.registry.get("strategy-weight-skill")
        if weight_skill is None:
            return {"error": "strategy-weight-skill not found"}
        weights = weight_skill.run(emotion)

        # 调度推荐流水线
        three_plans, warnings = self._run_recommendation_pipeline(
            emotion, time_info, session.get("preferences")
        )
        plan_data = three_plans[0] if three_plans else None

        # 调度 output-format-skill 生成回复
        output_skill = self.registry.get("output-format-skill")
        reply = output_skill.run(plan_data, emotion, weights, time_info) if (output_skill and plan_data) else \
                "觅没找到合适的方案，您稍微调调参数试试？"

        # 更新会话
        session["prev_emotion"] = emotion
        session["prev_weights"] = weights
        session["prev_time_info"] = time_info

        return {
            "reply": reply,
            "is_clarify": False,
            "emotion": emotion,
            "weights": weights,
            "time_info": time_info,
            "plan": plan_data,
            "three_plans": three_plans,
            "warnings": warnings,
        }

    def reset(self, session_id: str = "default"):
        """清除指定会话的所有状态。"""
        self.sessions.pop(session_id, None)

    def __repr__(self):
        return f"<Agent name='{self.name}' v{self.version} skills={len(self.registry)}>"
