"""
Agent 工具包：按文件拆分，便于自我更新时增删改单个工具。

- 内置工具：files, run_cmd, self_update, memory, web（见 BUILTIN_MODULES）。
- 扩展工具：在 agent/tools/ 下新增 custom_*.py，模块内定义 TOOLS = [tool1, ...]，
  get_tools() 会自动发现并加入。这样 agent 可通过 write_file 新增/修改工具文件实现自我扩展。
"""
import importlib
import sys
from pathlib import Path

# 内置模块（顺序即工具在列表中的顺序）
BUILTIN_MODULES = ["files", "run_cmd", "run_python_code", "self_update", "state", "memory", "web"]
# 扩展模块文件名前缀，agent 可添加 custom_xxx.py 注册新工具
CUSTOM_PREFIX = "custom_"


def _collect_from_module(module_name: str, package: str = "agent.tools"):
    """从指定模块收集 TOOLS 或 get_web_tools() 等返回的列表。"""
    try:
        mod = importlib.import_module(f".{module_name}", package=package)
    except Exception:
        return []
    if module_name == "web":
        return getattr(mod, "get_web_tools", lambda: getattr(mod, "TOOLS", []))()
    return list(getattr(mod, "TOOLS", []))


def _discover_custom():
    """发现 agent/tools/custom_*.py 并收集其 TOOLS。"""
    tools = []
    pkg_dir = Path(__file__).resolve().parent
    for path in sorted(pkg_dir.glob(f"{CUSTOM_PREFIX}*.py")):
        stem = path.stem
        if stem == "__init__":
            continue
        try:
            mod = importlib.import_module(f".{stem}", package="agent.tools")
            tools.extend(getattr(mod, "TOOLS", []))
        except Exception:
            continue
    return tools


def get_tools():
    """返回供 LangChain 使用的工具列表：先内置模块，再 custom_*.py 发现的扩展。"""
    tools = []
    for name in BUILTIN_MODULES:
        tools.extend(_collect_from_module(name))
    tools.extend(_discover_custom())
    return tools


# 兼容：外部可能 from agent.tools import read_file 等，从子模块再导出一次
def __getattr__(name):
    if name in ("read_file", "write_file", "list_dir"):
        from agent.tools import files
        return getattr(files, name)
    if name == "run_cmd":
        from agent.tools import run_cmd as m
        return m.run_cmd
    if name == "run_python_code":
        from agent.tools import run_python_code as m
        return m.run_python_code
    if name in ("update_system_prompt", "update_agent_config"):
        from agent.tools import self_update
        return getattr(self_update, name)
    if name in ("read_agent_state", "update_agent_state"):
        from agent.tools import state
        return getattr(state, name)
    if name in ("write_memory", "search_memories", "list_memories_by_date"):
        from agent.tools import memory
        return getattr(memory, name)
    if name == "web_research":
        from agent.tools import web
        return web.web_research
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
