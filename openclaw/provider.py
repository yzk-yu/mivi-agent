"""
OpenClaw Provider - LLM 提供商抽象
==================================
Provider 是 Agent 调用大模型的统一接口。
OpenClaw 支持多种 Provider（DeepSeek/Claude/GPT/本地模型），通过 openclaw.json 配置。
"""
import os
import json
from abc import ABC, abstractmethod


class Provider(ABC):
    """LLM Provider 抽象基类。所有具体 Provider 必须实现 chat() 方法。"""

    @abstractmethod
    def chat(self, system: str, user: str, **kwargs) -> str:
        """调用 LLM，返回字符串响应。"""
        pass

    @classmethod
    def from_config(cls, config: dict) -> "Provider":
        """根据 openclaw.json 的 providers 配置创建 Provider 实例。"""
        ptype = config.get("type", "deepseek")
        if ptype == "deepseek":
            return DeepSeekProvider(config)
        raise ValueError(f"Unsupported provider type: {ptype}")


class DeepSeekProvider(Provider):
    """DeepSeek LLM Provider，封装 DeepSeek API 调用。"""

    def __init__(self, config: dict):
        self.model = config.get("model", "deepseek-chat")
        self.base_url = config.get("baseURL", "https://api.deepseek.com/v1")
        # API key 支持 ${ENV_VAR} 占位符
        key_cfg = config.get("apiKey", "${DEEPSEEK_API_KEY}")
        if key_cfg.startswith("${") and key_cfg.endswith("}"):
            env_name = key_cfg[2:-1]
            self.api_key = os.getenv(env_name, "")
        else:
            self.api_key = key_cfg

    def chat(self, system: str, user: str, **kwargs) -> str:
        """调用 DeepSeek API。委托给 app.call_deepseek（复用现有实现）。"""
        # 延迟 import 避免循环依赖
        import sys
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        from app import call_deepseek
        return call_deepseek(system, user)

    def __repr__(self):
        return f"<DeepSeekProvider model={self.model}>"
