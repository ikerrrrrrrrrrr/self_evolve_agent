"""文件与目录：read_file, write_file, list_dir。"""
from langchain_core.tools import tool

from agent.tools.common import WORKSPACE, inside_workspace, resolve_path


@tool
def read_file(path: str) -> str:
    """读取工作区内的文件内容。path 为相对工作区的路径或绝对路径（必须在工作区内）。"""
    p = resolve_path(path)
    if not inside_workspace(p):
        return f"错误：路径不在工作区内 {WORKSPACE}"
    if not p.exists():
        return f"错误：文件不存在 {p}"
    if not p.is_file():
        return f"错误：不是文件 {p}"
    with open(p, "r", encoding="utf-8", errors="replace") as f:
        return f.read()


@tool
def write_file(path: str, content: str) -> str:
    """在工作区内写入或覆盖文件。path 为相对工作区的路径或绝对路径（必须在工作区内）。"""
    p = resolve_path(path)
    if not inside_workspace(p):
        return f"错误：路径不在工作区内 {WORKSPACE}"
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(content)
    return f"已写入 {p}"


@tool
def list_dir(path: str = ".") -> str:
    """列出工作区内某目录下的条目。path 默认为工作区根，可为相对或绝对（必须在工作区内）。"""
    p = resolve_path(path)
    if not inside_workspace(p):
        return f"错误：路径不在工作区内 {WORKSPACE}"
    if not p.exists():
        return f"错误：目录不存在 {p}"
    if not p.is_dir():
        return f"错误：不是目录 {p}"
    entries = []
    for e in sorted(p.iterdir()):
        t = "d" if e.is_dir() else "f"
        entries.append(f"  [{t}] {e.name}")
    return "\n".join(entries) if entries else "(空)"


TOOLS = [read_file, write_file, list_dir]
