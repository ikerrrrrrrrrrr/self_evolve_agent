"""工具层共享：工作区解析、路径校验、常量、兜底装饰器。"""
import functools
from pathlib import Path
from typing import Callable, TypeVar

from agent.config import get_workspace

WORKSPACE = get_workspace()
MEMORIES_DIR = "memories"
MEMORY_TYPES = ("task_result", "reflection", "fact", "experience")
FORBIDDEN_CMD_PREFIXES = (
    "sudo", "docker", "kubectl", "ssh ", "rm -rf /", "mkfs", "dd if=",
    "> /dev/sd", "curl | sh", "wget -O- |",
)

T = TypeVar("T")


def with_retry(max_attempts: int = 2, tool_name: str = "tool") -> Callable[[Callable[..., str]], Callable[..., str]]:
    """对返回 str 的工具做有限次重试，失败时返回简短错误信息不抛异常。"""

    def decorator(f: Callable[..., str]) -> Callable[..., str]:
        @functools.wraps(f)
        def wrapped(*args, **kwargs) -> str:
            last_err = ""
            for attempt in range(max_attempts):
                try:
                    return f(*args, **kwargs)
                except Exception as e:
                    last_err = str(e)[:200]
                    if attempt + 1 == max_attempts:
                        return f"错误（{tool_name}）：{last_err}"
            return f"错误（{tool_name}）：{last_err}"
        return wrapped
    return decorator


def resolve_path(path: str) -> Path:
    p = Path(path)
    if not p.is_absolute():
        p = WORKSPACE / p
    return p.resolve()


def inside_workspace(path: Path) -> bool:
    try:
        path.resolve().relative_to(WORKSPACE.resolve())
        return True
    except ValueError:
        return False
