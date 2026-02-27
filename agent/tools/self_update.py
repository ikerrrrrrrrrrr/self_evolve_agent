"""自我更新：update_system_prompt, update_agent_config。"""
import json

from langchain_core.tools import tool

from agent.config import load_config_raw, save_config, save_system_prompt


@tool
def update_system_prompt(new_content: str) -> str:
    """用新内容完全替换当前 Agent 的系统提示词。用于自我更新：改进后续对话中的行为、约束或风格。不涉及模型本身。"""
    save_system_prompt(new_content)
    return "已更新系统提示词，后续对话将使用新提示词。"


@tool
def update_agent_config(updates_json: str) -> str:
    """根据传入的 JSON 对象更新 Agent 配置（如 collaboration_rules、layers 等）。用于自我更新协作方式与层级。示例：'{\"collaboration_rules\": \"先规划再执行\"}'"""
    try:
        updates = json.loads(updates_json)
    except json.JSONDecodeError as e:
        return f"错误：无效 JSON - {e}"
    if not isinstance(updates, dict):
        return "错误：需要传入 JSON 对象"
    cfg = load_config_raw()
    cfg.update(updates)
    save_config(cfg)
    return "已更新配置：" + json.dumps(updates, ensure_ascii=False)


TOOLS = [update_system_prompt, update_agent_config]
