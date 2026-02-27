"""调度器配置：工作区内的 JSON，与 agent 共用工作区。"""
import json
import os
from pathlib import Path

WORKSPACE = Path(os.environ.get("WORKSPACE", os.environ.get("AGENT_WORKSPACE", "")) or str(Path(__file__).resolve().parent.parent))
CONFIG_PATH = WORKSPACE / "scheduler_config.json"

DEFAULT = {
    "idle_interval_minutes": 5,
    "idle_prompt": "目前没有用户任务。若当前目标或待办非空，请优先从中选一件事做；否则再根据你的人设：用 web_research 查一个具体问题或与近期经历相关的小话题（可参考上面「近期经历摘要」），避免查「XX年XX行业趋势」这类大题目；也可以写反思、回顾记忆或看看今天产生了什么。做完用一句话总结并结束，不要问用户下一步。",
    "incoming_file": "scheduler/incoming.txt",
    "poll_interval_seconds": 10,
}


def load() -> dict:
    WORKSPACE.mkdir(parents=True, exist_ok=True)
    if not CONFIG_PATH.exists():
        save(DEFAULT)
        return DEFAULT.copy()
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return {**DEFAULT, **json.load(f)}


def save(cfg: dict) -> None:
    WORKSPACE.mkdir(parents=True, exist_ok=True)
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def get_workspace() -> Path:
    return WORKSPACE
