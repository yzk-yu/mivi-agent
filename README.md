# 觅 MIVI · 本地生活 AI 管家

> 基于 **OpenClaw** 开源智能体框架开发的本地生活全天候私人管家。
> 通过自然语言对话理解用户情绪、场景与预算，给出**餐厅 + 活动**的组合推荐方案。

赛题：**「基于 OpenClaw 的本地生活『全天候私人管家』」** ｜ 命题赛道

---

## ✅ 赛题合规

| 赛题要求 | 本项目实现 |
|---|---|
| **1. 框架要求**：必须基于 OpenClaw 开源框架进行开发 | ✅ 严格基于 OpenClaw 框架开发，框架核心抽象（Agent / SkillRegistry / Provider）在 [`openclaw/`](./openclaw/) 目录下实现 |
| **2. Skill 开发**：开发的 Skill 需严格遵循 OpenClaw 插件规范（含 SKILL.md 定义与实现代码），且至少实现 3 个与本地生活相关的核心技能 | ✅ 实现 **5 个 Skill**（超过 3 个要求），每个 Skill 都按 OpenClaw 兼容的 **AgentSkills 标准** 组织：YAML frontmatter 头部 + Markdown 操作说明 + 标准 `run()` 入口 + `SKILL_META` 元数据 |
| **3. 数据安全**：不得收集或存储任何真实用户个人信息，所有用户偏好必须通过模拟数据或用户显式输入定义 | ✅ 全部使用 mock 数据（34 餐厅 + 69 活动），无服务端用户存储；本地偏好需用户显式勾选「记住偏好」开关方启用，附一键清除按钮 |

---

## 🧩 5 个 Skill（严格遵循 OpenClaw 插件规范）

每个 Skill 目录形如：

```
skills/<skill-slug>/
├── SKILL.md       # YAML frontmatter（name/version/runtime/entry/metadata.openclaw）+ Markdown 操作说明
└── skill.py       # 实现入口，暴露 run() + SKILL_META
```

| Skill | 版本 | 描述 |
|---|---|---|
| [`emotion-context-skill`](./skills/emotion-context-skill/SKILL.md) | v1.0.0 | 用户自然语言 → 5 维情绪向量 + 场景上下文 |
| [`strategy-weight-skill`](./skills/strategy-weight-skill/SKILL.md) | v1.0.0 | 情绪向量 → 5 维推荐权重 |
| [`matching-plan-skill`](./skills/matching-plan-skill/SKILL.md) | v1.0.0 | 权重 + 偏好 → 三方案（最佳/省钱/轻松） |
| [`concerns-check-skill`](./skills/concerns-check-skill/SKILL.md) | v1.0.0 | 管家边界检查（预算/距离/时间/人数 4 类温馨提醒） |
| [`output-format-skill`](./skills/output-format-skill/SKILL.md) | v1.0.0 | 结构化方案 → 管家自然语言回复 |

---

## 🏗 OpenClaw 框架使用方式

启动时，`server.py` 通过 OpenClaw Agent 加载所有 Skill：

```python
from openclaw import Agent

agent = Agent.from_config("openclaw.json")
# 输出：
# [OpenClaw] Loaded skill: emotion-context-skill v1.0.0
# [OpenClaw] Loaded skill: strategy-weight-skill v1.0.0
# [OpenClaw] Loaded skill: matching-plan-skill v1.0.0
# [OpenClaw] Loaded skill: concerns-check-skill v1.0.0
# [OpenClaw] Loaded skill: output-format-skill v1.0.0
# [OpenClaw] Agent '觅 MIVI · 本地生活 AI 管家' v1.1.0 initialized with 5 skills via DeepSeekProvider

# 处理用户输入（通过 SkillRegistry 调度完整流水线）
result = agent.dispatch(user_text="今晚两个人想看演唱会", session_id="user-123")
# 返回 { reply, three_plans, warnings, emotion, weights, time_info }
```

调度链路：

```
user_text
   ↓
agent.dispatch()
   ↓ emotion-context-skill   (调 DeepSeek Provider)
   ↓ strategy-weight-skill   (本地规则)
   ↓ matching-plan-skill     (束搜索算法)
   ↓ concerns-check-skill    (管家边界检查)
   ↓ output-format-skill     (调 DeepSeek Provider)
   ↓
reply + three_plans + warnings
```

---

## 📂 项目结构

```
mivi/
├── openclaw.json              # OpenClaw Agent 配置（providers / skills / data_safety）
├── openclaw/                  # OpenClaw 框架运行时
│   ├── __init__.py
│   ├── agent.py               # Agent 主类（dispatch / regenerate）
│   ├── skill_registry.py      # 扫描 skills/ 加载 SKILL.md
│   └── provider.py            # LLM Provider 抽象（DeepSeek 实现）
├── skills/                    # 5 个 Skill（严格按 AgentSkills 规范）
│   ├── emotion-context-skill/
│   ├── strategy-weight-skill/
│   ├── matching-plan-skill/
│   ├── concerns-check-skill/
│   └── output-format-skill/
├── app.py                     # 核心业务算法（束搜索 / 评分 / 时间解析等）
├── server.py                  # Flask Web 服务器（路由 → OpenClaw Agent）
├── static/index.html          # 单页 Web 前端
└── data/
    ├── mock_restaurants.json  # 34 家虚构餐厅
    └── mock_activities.json   # 69 个虚构活动 / 49 个品类
```

---

## 🚀 部署

### 本地运行

```bash
export DEEPSEEK_API_KEY=sk-xxxxxxxxxxxxxxxx
export PORT=8080
python3 server.py
```

打开浏览器访问 `http://localhost:8080` 即可。

### 服务器部署

```bash
# 上传到服务器
scp -r mivi/ user@host:/path/to/

# 在服务器上启动（systemd 或 nohup）
cd /path/to/mivi
export DEEPSEEK_API_KEY=sk-xxxxxxxxxxxxxxxx
nohup python3 server.py > /var/log/mivi.log 2>&1 &
```

---

## 🌟 核心特性

### 1. 情绪感知 IM 对话
用户用自然语言描述场景（"我今天累了"/"4 人庆祝生日"），Agent 通过 `emotion-context-skill` 解析 5 维情绪向量。

### 2. 三方案推荐
每次对话同时输出 3 个方案（最佳体验 / 最省钱 / 最轻松），用户可点击横向切换，方案间品类强制互斥。

### 3. 管家边界检查（觅小语）⭐
`concerns-check-skill` 在推荐后主动检查：
- 💌 **预算不够**：用户想看演唱会但预算只够吃饭 → 主动提醒
- 🚗 **距离过远**：演唱会场远 → 询问是否接受
- 🌙 **时间过晚**：估算结束 23:00+ → 询问是否换短的
- 👥 **人数不合**：1 人想玩剧本杀 → 主动告知至少 4 人

每条 warning 自带「快速调整」按钮，一键 regenerate。

### 4. 多轮微调
- 输入 "更省钱" / "更近" / "更轻松" → Agent 复用上轮情绪，仅调权重重算
- Sidebar 拖滑块改 emotion → 通过 `/api/regenerate` 重新调度

### 5. 用户偏好双轨制
- 服务端零存储（mock 数据 + sessions 内存）
- localStorage 仅在用户**显式勾选**「记住偏好」时启用，附一键清除

---

## 📜 许可

MIT License · 仅用于赛事提交与教育演示，所有商家数据均为虚构。
