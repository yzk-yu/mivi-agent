"""
OpenClaw SkillRegistry - Skill 加载器
====================================
扫描 skills/ 目录，加载每个子目录下的 SKILL.md（含 YAML frontmatter）+ skill.py 实现。

符合 AgentSkills 规范：
  skills/
    └── <skill-slug>/
        ├── SKILL.md     # YAML frontmatter (name, description, version) + Markdown 指令
        └── skill.py     # 实现入口，暴露 run() 函数和 SKILL_META 元数据
"""
import os
import re
import sys
import importlib.util
from typing import Optional


class Skill:
    """单个 Skill 的运行时表示。"""

    def __init__(self, slug: str, dir_path: str, metadata: dict, run_func, raw_md: str = ""):
        self.slug = slug                # 目录名（也是 Skill 唯一标识）
        self.dir_path = dir_path        # SKILL 目录绝对路径
        self.metadata = metadata        # YAML frontmatter 解析后的 dict
        self.run = run_func             # 实现入口（callable）
        self.raw_md = raw_md            # 完整 Markdown 内容（供 Agent 注入到 LLM context）

    @property
    def name(self) -> str:
        return self.metadata.get("name", self.slug)

    @property
    def description(self) -> str:
        return self.metadata.get("description", "")

    @property
    def version(self) -> str:
        return self.metadata.get("version", "0.0.0")

    def __repr__(self):
        return f"<Skill {self.slug} v{self.version}>"


class SkillRegistry:
    """
    Skill 注册器，扫描 skills/ 目录加载所有 Skill。
    """

    def __init__(self, skills_root: str):
        """
        Args:
            skills_root: skills/ 目录的绝对路径
        """
        self.skills_root = skills_root
        self._skills: dict[str, Skill] = {}

    def load_all(self) -> dict[str, Skill]:
        """扫描 skills_root 下所有子目录，加载每一个 Skill。"""
        if not os.path.isdir(self.skills_root):
            raise FileNotFoundError(f"Skills directory not found: {self.skills_root}")

        for entry in sorted(os.listdir(self.skills_root)):
            sub = os.path.join(self.skills_root, entry)
            if not os.path.isdir(sub):
                continue
            skill_md = os.path.join(sub, "SKILL.md")
            skill_py = os.path.join(sub, "skill.py")
            if not os.path.isfile(skill_md) or not os.path.isfile(skill_py):
                # 不符合 AgentSkills 规范的目录跳过
                continue
            try:
                skill = self._load_one(entry, sub, skill_md, skill_py)
                self._skills[skill.slug] = skill
                print(f"  [OpenClaw] Loaded skill: {skill.slug} v{skill.version}")
            except Exception as ex:
                print(f"  [OpenClaw] FAILED loading {entry}: {ex}")

        return self._skills

    def _load_one(self, slug: str, dir_path: str, skill_md_path: str, skill_py_path: str) -> Skill:
        # 1. 解析 SKILL.md 的 YAML frontmatter
        with open(skill_md_path, "r", encoding="utf-8") as f:
            content = f.read()
        metadata, body = self._parse_frontmatter(content)

        # 2. 动态加载 skill.py，找 run() 入口
        module_name = f"openclaw_skill_{slug.replace('-', '_')}"
        spec = importlib.util.spec_from_file_location(module_name, skill_py_path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        # 优先用 SKILL_META["entry"]，否则用 run 函数
        run_func = None
        if hasattr(module, "SKILL_META") and "entry" in module.SKILL_META:
            run_func = module.SKILL_META["entry"]
        elif hasattr(module, "run"):
            run_func = module.run
        else:
            raise AttributeError(f"skill.py must define run() or SKILL_META['entry']")

        return Skill(slug=slug, dir_path=dir_path, metadata=metadata,
                     run_func=run_func, raw_md=body)

    @staticmethod
    def _parse_frontmatter(content: str) -> tuple:
        """
        解析 Markdown 的 YAML frontmatter（--- 包裹的 YAML 头部）。
        返回 (metadata_dict, body_str)。
        """
        # 匹配 --- yaml --- 头部
        m = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)", content, re.DOTALL)
        if not m:
            return {}, content
        yaml_text = m.group(1)
        body = m.group(2)
        # 简单 YAML 解析（仅支持 key: value 单行 + 简单列表）
        # 比依赖 PyYAML 简单
        metadata = {}
        for line in yaml_text.split("\n"):
            line = line.rstrip()
            if not line or line.startswith("#"):
                continue
            if ":" not in line:
                continue
            key, _, val = line.partition(":")
            key = key.strip()
            val = val.strip()
            # 去引号
            if (val.startswith('"') and val.endswith('"')) or \
               (val.startswith("'") and val.endswith("'")):
                val = val[1:-1]
            metadata[key] = val
        return metadata, body

    def get(self, slug: str) -> Optional[Skill]:
        """按 slug 获取 Skill。"""
        return self._skills.get(slug)

    def list(self) -> list:
        """列出所有已加载 Skill。"""
        return list(self._skills.values())

    def __len__(self):
        return len(self._skills)

    def __contains__(self, slug):
        return slug in self._skills
