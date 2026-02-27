"""执行 Python 代码片段：写入临时文件后运行，返回 stdout/stderr/退出码。要求写代码后必须执行并以运行结果为准。"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from langchain_core.tools import tool

from agent.tools.common import WORKSPACE


@tool
def run_python_code(code: str) -> str:
    """在工作区内执行一段 Python 代码。传入代码字符串，会写入临时 .py 文件后执行，返回标准输出、标准错误与退出码。
    写代码后必须用本工具执行，并以真实运行结果为准做总结，避免只写不跑。"""
    code = (code or "").strip()
    if not code:
        return "错误：代码为空"
    tmp_dir = WORKSPACE / ".tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".py",
            delete=False,
            dir=str(tmp_dir),
            encoding="utf-8",
        ) as f:
            f.write(code)
            path = Path(f.name)
        try:
            r = subprocess.run(
                [sys.executable, str(path)],
                cwd=str(WORKSPACE),
                capture_output=True,
                text=True,
                timeout=60,
                env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            )
            out = (r.stdout or "").strip() or "(无标准输出)"
            err = (r.stderr or "").strip()
            if err:
                out += "\nstderr: " + err
            if r.returncode != 0:
                out += f"\n退出码: {r.returncode}"
            return out
        finally:
            try:
                path.unlink(missing_ok=True)
            except Exception:
                pass
    except subprocess.TimeoutExpired:
        return "错误：执行超时(60s)"
    except Exception as e:
        return f"错误：{e}"


TOOLS = [run_python_code]
