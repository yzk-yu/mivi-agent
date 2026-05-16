"""
觅 MIVI - 本地生活 Agent · Flask Web Server
==============================================
所有 Skill 调度都通过 OpenClaw Agent 进行（符合赛题第 1、2 条要求）。

OpenClaw Agent 自动加载 skills/ 目录下所有符合 AgentSkills 规范的 Skill：
  - emotion-context-skill   情绪向量解析
  - strategy-weight-skill   权重生成
  - matching-plan-skill     方案匹配（含三方案）
  - concerns-check-skill    管家边界检查
  - output-format-skill     管家自然语言输出
"""

from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
import os, sys

sys.path.insert(0, os.path.dirname(__file__))

# 通过 OpenClaw 框架加载和调度 Skill
from openclaw import Agent

# 兼容旧调用：保留对 ADJUSTMENT_KEYWORDS 的 import（不直接调用业务函数）
from app import ADJUSTMENT_KEYWORDS

app = Flask(__name__, static_folder="static")
CORS(app)

# 初始化 OpenClaw Agent（启动时一次性加载所有 Skill）
agent = Agent.from_config("openclaw.json")
print(f"[server] OpenClaw Agent ready: {agent}")


@app.route("/")
def index():
    return send_from_directory("static", "index.html")


@app.route("/api/chat", methods=["POST"])
def chat():
    data        = request.json or {}
    user_input  = data.get("message", "").strip()
    session_id  = data.get("session_id", "default")
    preferences = data.get("preferences", None)

    if not user_input:
        return jsonify({"error": "消息不能为空"}), 400

    is_adjustment = any(kw in user_input for kw in ADJUSTMENT_KEYWORDS)

    try:
        result = agent.dispatch(
            user_text=user_input,
            session_id=session_id,
            adjustment=user_input if is_adjustment else None,
            preferences=preferences,
        )
        return jsonify(result)
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500


@app.route("/api/reset", methods=["POST"])
def reset():
    data = request.json or {}
    sid  = data.get("session_id", "default")
    agent.reset(sid)
    return jsonify({"ok": True})


@app.route("/api/regenerate", methods=["POST"])
def regenerate():
    """用户在 sidebar 手动调整 emotion 后，跳过情绪解析重新生成方案。"""
    data = request.json or {}
    session_id        = data.get("session_id", "default")
    adjusted_emotion  = data.get("emotion") or {}
    time_info         = data.get("time_info") or {"scope": "今晚", "start_hour": 18, "periods": ["dinner"]}
    preferences       = data.get("preferences")

    if not adjusted_emotion:
        return jsonify({"error": "缺少 emotion 数据"}), 400

    try:
        result = agent.regenerate(
            emotion=adjusted_emotion,
            time_info=time_info,
            session_id=session_id,
            preferences=preferences,
        )
        return jsonify(result)
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
