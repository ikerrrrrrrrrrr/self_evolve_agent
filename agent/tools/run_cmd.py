"""工作区内执行 shell：run_cmd。超时由 agent_config.json 的 run_cmd_timeout_seconds 控制（默认 600，0 表示不限制）。"""
import os
import subprocess

from langchain_core.tools import tool

from agent.tools.common import FORBIDDEN_CMD_PREFIXES, WORKSPACE

# 未配置或 0 时使用的上限（秒），避免无限等待
RUN_CMD_MAX_CAP = 7200


def _get_timeout() -> int:
    """从配置读取 run_cmd 超时（秒）；0 或未设则返回 None（不限制，但内部用 RUN_CMD_MAX_CAP 封顶）。"""
    try:
        from agent.config import load_config
        cfg = load_config()
        t = int(cfg.get("run_cmd_timeout_seconds", 600))
        if t <= 0:
            return RUN_CMD_MAX_CAP
        return min(t, RUN_CMD_MAX_CAP)
    except Exception:
        return 600


@tool
def run_cmd(cmd: str) -> str:
    """在工作区目录下执行一条 shell 命令。禁止 sudo/docker/ssh/破坏性系统命令。仅用于运行脚本、pip、conda、python 等。
    单次最长等待时间由配置 run_cmd_timeout_seconds 决定（默认 600 秒，可在 agent_config.json 中改为 900/3600 等以支持装大包或训练）；0 表示不限制（内部上限 2 小时）。动环境/装包前务必遵守 Conda 引导：不在 base 内操作，先 conda env list 再决定用现有环境或新建。"""
    for bad in FORBIDDEN_CMD_PREFIXES:
        if bad in cmd:
            return f"错误：不允许包含 {bad!r}"
    timeout = _get_timeout()
    try:
        r = subprocess.run(
            cmd,
            shell=True,
            cwd=str(WORKSPACE),
            capture_output=True,
            text=True,
            timeout=timeout,
            env={**os.environ, "PWD": str(WORKSPACE)},
        )
        out = (r.stdout or "").strip() or "(无标准输出)"
        err = (r.stderr or "").strip()
        if err:
            out += f"\nstderr: {err}"
        if r.returncode != 0:
            out += f"\n退出码: {r.returncode}"
        return out
    except subprocess.TimeoutExpired:
        return f"错误：命令超时({timeout}s)，可在 agent_config.json 中增大 run_cmd_timeout_seconds"
    except Exception as e:
        return f"错误：{e}"


TOOLS = [run_cmd]
