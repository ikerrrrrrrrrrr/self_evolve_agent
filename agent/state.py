"""
Agent 状态文件：目标、待办、需求维度、技能清单。
供每次调用前注入提示，并由 agent 通过工具或调度器/后处理更新。
"""
import json
from pathlib import Path
from typing import Optional

from agent.config import get_workspace

# 状态文件路径：可由配置覆盖，默认工作区根目录
STATE_FILENAME = "agent_state.json"

# 需求衰减：每轮醒来时各需求减去该值，不低于 NEEDS_FLOOR
DECAY_PER_WAKE = 0.02
NEEDS_FLOOR = 0.1

DEFAULT_STATE = {
    "current_goal": "",
    "todos": [],
    "needs": {"growth": 0.5, "curiosity": 0.5, "order": 0.5, "capability": 0.5},
    "skills": [],  # 可 str 或 {"name": str, "theory": 0-100, "practice": 0-100}
}


def get_state_path() -> Path:
    return get_workspace() / STATE_FILENAME


def _normalize_skills(skills: list) -> list:
    """统一为 [{"name": str, "theory": int, "practice": int}]，兼容旧版字符串列表。"""
    out = []
    for s in (skills or [])[:50]:
        if isinstance(s, dict) and "name" in s:
            out.append({
                "name": str(s["name"]),
                "theory": int(s.get("theory", 0)),
                "practice": int(s.get("practice", 0)),
            })
        else:
            out.append({"name": str(s), "theory": 0, "practice": 0})
    return out


def load_state() -> dict:
    """加载状态文件；不存在则返回默认状态（不落盘，首次写入由工具或 run 触发）。"""
    path = get_state_path()
    if not path.exists():
        return dict(DEFAULT_STATE)
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        state = {**DEFAULT_STATE, **data}
        state["needs"] = {**DEFAULT_STATE["needs"], **(state.get("needs") or {})}
        state["skills"] = _normalize_skills(state.get("skills"))
        return state
    except Exception:
        return dict(DEFAULT_STATE)


def save_state(state: dict) -> None:
    """写入状态文件；只保留约定字段。skills 统一为 [{"name", "theory", "practice"}]。"""
    path = get_state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    skills = _normalize_skills(state.get("skills"))
    out = {
        "current_goal": state.get("current_goal", ""),
        "todos": state.get("todos", []),
        "needs": {**DEFAULT_STATE["needs"], **(state.get("needs") or {})},
        "skills": skills,
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)


def decay_needs(state: dict) -> None:
    """需求衰减（按轮次）：每轮醒来调用，各需求减去 DECAY_PER_WAKE，不低于 NEEDS_FLOOR。会原地修改 state，需随后 save_state。"""
    needs = state.get("needs") or {}
    for k in list(DEFAULT_STATE["needs"]):
        v = float(needs.get(k, 0.5))
        state.setdefault("needs", {})[k] = max(NEEDS_FLOOR, v - DECAY_PER_WAKE)


def update_state_from_trace(trace: list, final_answer: str) -> None:
    """根据本轮执行结果客观更新状态（needs/skills）。仅实践成功才显著提升：run_python_code 成功则提升 growth、capability 与 Python实践 的 practice。"""
    state = load_state()
    needs = dict(state.get("needs") or DEFAULT_STATE["needs"])
    skills = _normalize_skills(state.get("skills"))
    updated = False
    for turn in trace:
        if not isinstance(turn, dict):
            continue
        if turn.get("cause_by") == "run_python_code" and turn.get("role") == "tool":
            content = (turn.get("content") or "").strip()
            success = bool(content and not content.startswith("错误"))
            if success:
                needs["growth"] = min(1.0, float(needs.get("growth", 0.5)) + 0.05)
                needs["capability"] = min(1.0, float(needs.get("capability", 0.5)) + 0.05)
                # 仅实践成功才显著更新技能：Python实践 practice +15
                found = False
                for s in skills:
                    if s.get("name") == "Python实践":
                        s["practice"] = min(100, s.get("practice", 0) + 15)
                        found = True
                        break
                if not found:
                    skills.append({"name": "Python实践", "theory": 0, "practice": 15})
                skills = skills[:31]
                updated = True
            else:
                needs["growth"] = max(NEEDS_FLOOR, float(needs.get("growth", 0.5)) - 0.02)
                updated = True
            break
    if updated:
        state["needs"] = needs
        state["skills"] = skills
        save_state(state)


def get_next_task() -> Optional[str]:
    """从状态中取一条待办作为本轮任务（带简单优先级：取列表第一条）。不消费待办，由 agent 通过 update_agent_state 标记完成。"""
    state = load_state()
    todos = state.get("todos") or []
    if not todos:
        return None
    first = todos[0]
    if isinstance(first, dict):
        return (first.get("text") or first.get("content") or str(first)).strip()
    return str(first).strip() or None


def format_state_for_prompt(state: dict) -> str:
    """将状态格式化为可注入系统提示的文本。"""
    goal = (state.get("current_goal") or "").strip()
    todos = state.get("todos") or []
    needs = state.get("needs") or {}
    skills = state.get("skills") or []
    lines = []
    if goal:
        lines.append(f"当前目标：{goal}")
    else:
        lines.append("当前目标：（未设定）")
    if todos:
        lines.append("待办：" + "；".join(str(t) for t in todos[:20]))
    else:
        lines.append("待办：（无）")
    if needs:
        parts = [f"{k}={v}" for k, v in needs.items()]
        lines.append("需求维度（0~1）：" + "，".join(parts))
    if skills:
        parts = []
        for s in skills[:30]:
            if isinstance(s, dict):
                parts.append(f"{s.get('name', '')}(理论{s.get('theory', 0)}/实践{s.get('practice', 0)})")
            else:
                parts.append(str(s))
        lines.append("技能/能力清单：" + "，".join(parts))
    return "\n".join(lines)
