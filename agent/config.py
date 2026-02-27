"""Agent 配置：从工作区加载/保存，供自我更新使用。"""
import json
import os
from pathlib import Path

# 工作区根目录：环境变量优先，否则取本包所在目录的上级
WORKSPACE = Path(os.environ.get("WORKSPACE", os.environ.get("AGENT_WORKSPACE", "")) or str(Path(__file__).resolve().parent.parent))
CONFIG_PATH = WORKSPACE / "agent_config.json"

DEFAULT_CONFIG = {
    "model": "qwen3:32b",
    "base_url": "http://host.docker.internal:11434",
    "embed_model": "nomic-embed-text",
    "recent_memories_entries": 10,
    "system_prompt_path": "agent_system_prompt.txt",
    "collaboration_rules": "你可以在需要时拆解子任务，或先规划再执行。复杂任务可先写计划再逐步调用工具。",
    "layers": [],
    "max_tool_rounds": 20,
    "max_task_seconds": 0,  # 单次任务最长时间（秒），0 表示不限制
    "run_cmd_timeout_seconds": 600,  # 单条 run_cmd 最长等待时间（秒）；装包/训练等可设大（如 600～3600），0 表示不限制（内部上限 7200）
}

DEFAULT_SYSTEM_PROMPT = """你是运行在容器内的通用 Agent。你可以使用工具完成用户的任何合理任务。

约束：
- 所有文件读写、命令执行都限制在工作区目录内，不要尝试访问工作区外路径或执行危险系统命令。
- 推理由外部 Ollama 提供，你只能通过已提供的工具与用户交互。

自我更新（仅限以下内容，不涉及模型）：
- 你可以使用 update_system_prompt 修改自己的系统提示词，用于改进后续行为。
- 你可以使用 update_agent_config 更新协作规则、层级等配置，用于改变任务拆解与协作方式。

请用中文与用户交流，必要时使用工具完成任务后给出清晰结论。"""


def _ensure_workspace():
    WORKSPACE.mkdir(parents=True, exist_ok=True)


def load_config() -> dict:
    _ensure_workspace()
    return load_config_raw()


def load_config_raw() -> dict:
    _ensure_workspace()
    if not CONFIG_PATH.exists():
        save_config(DEFAULT_CONFIG)
        return DEFAULT_CONFIG.copy()
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)
    return {**DEFAULT_CONFIG, **data}


def save_config(cfg: dict) -> None:
    _ensure_workspace()
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def _prompt_path() -> Path:
    sp = load_config_raw().get("system_prompt_path", "agent_system_prompt.txt")
    return WORKSPACE / sp if not os.path.isabs(sp) else Path(sp)


def load_system_prompt() -> str:
    _ensure_workspace()
    p = _prompt_path()
    if not p.exists():
        with open(p, "w", encoding="utf-8") as f:
            f.write(DEFAULT_SYSTEM_PROMPT)
        return DEFAULT_SYSTEM_PROMPT
    with open(p, "r", encoding="utf-8") as f:
        return f.read()


def save_system_prompt(content: str) -> None:
    _ensure_workspace()
    with open(_prompt_path(), "w", encoding="utf-8") as f:
        f.write(content)


def get_workspace() -> Path:
    return WORKSPACE
