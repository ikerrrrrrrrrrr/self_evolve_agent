"""状态文件读写：read_agent_state, update_agent_state。供 agent 查看与更新目标、待办、需求、技能。"""
import json

from langchain_core.tools import tool

from agent.state import load_state, save_state


@tool
def read_agent_state() -> str:
    """读取当前 Agent 状态（目标、待办、需求维度、技能清单）。用于了解自己当前的目标与待办后再决定行动。"""
    state = load_state()
    return json.dumps(state, ensure_ascii=False, indent=2)


@tool
def update_agent_state(updates_json: str) -> str:
    """用 JSON 对象更新 Agent 状态（部分更新即可）。字段：current_goal（当前目标）、todos（待办列表）、needs（需求维度，如 {\"growth\":0.6,\"curiosity\":0.5}）、skills（技能清单）。示例：'{\"current_goal\":\"学习 Python\",\"todos\":[\"读文档\",\"写小脚本\"]}'"""
    try:
        updates = json.loads(updates_json)
    except json.JSONDecodeError as e:
        return f"错误：无效 JSON - {e}"
    if not isinstance(updates, dict):
        return "错误：需要传入 JSON 对象"
    state = load_state()
    if "current_goal" in updates:
        state["current_goal"] = str(updates["current_goal"])
    if "todos" in updates:
        state["todos"] = list(updates["todos"]) if isinstance(updates["todos"], list) else [str(updates["todos"])]
    if "needs" in updates and isinstance(updates["needs"], dict):
        state["needs"] = {**state.get("needs", {}), **updates["needs"]}
    if "skills" in updates:
        state["skills"] = list(updates["skills"]) if isinstance(updates["skills"], list) else [str(updates["skills"])]
    save_state(state)
    return "已更新状态：" + json.dumps(state, ensure_ascii=False)


TOOLS = [read_agent_state, update_agent_state]
