"""记忆：write_memory, search_memories, list_memories_by_date。"""
import json
from datetime import datetime, timezone
from pathlib import Path

from langchain_core.tools import tool

from agent.memory_rag import list_memories_by_date as _list_memories_by_date, search_memories as _search_memories
from agent.tools.common import MEMORIES_DIR, MEMORY_TYPES, WORKSPACE


def _memories_day_dir() -> Path:
    now = datetime.now(timezone.utc)
    d = WORKSPACE / MEMORIES_DIR / now.strftime("%Y") / now.strftime("%m") / now.strftime("%d")
    d.mkdir(parents=True, exist_ok=True)
    return d


@tool
def write_memory(
    content: str,
    memory_type: str = "task_result",
    task_or_question: str = "",
    summary: str = "",
    session_id: str = "",
) -> str:
    """将一条记忆写入工作区 memories/年/月/日/ 目录。content 为记忆正文；memory_type 取 task_result（任务结果）、reflection（反思）、fact（稳定事实/偏好）、experience（经历）之一；task_or_question、summary、session_id 为可选 metadata。"""
    memory_type = (memory_type or "task_result").strip().lower()
    if memory_type not in MEMORY_TYPES:
        return f"错误：memory_type 须为 {MEMORY_TYPES} 之一"
    now = datetime.now(timezone.utc)
    created_at = now.isoformat()
    ts = now.strftime("%Y%m%d_%H%M%S")
    record = {
        "task_or_question": (task_or_question or "").strip(),
        "answer_or_content": (content or "").strip(),
        "type": memory_type,
        "created_at": created_at,
        "session_id": (session_id or "").strip(),
        "summary": (summary or "").strip(),
    }
    day_dir = _memories_day_dir()
    path = day_dir / f"{ts}_{memory_type}.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(record, f, ensure_ascii=False, indent=2)
    return f"已写入记忆 {path}"


@tool
def search_memories(query: str, k: int = 5) -> str:
    """按问题检索记忆（RAG）。query 为自然语言问题或关键词，k 为返回条数（默认 5）。用于大致检索历史任务与反思。"""
    return _search_memories(query, k=k)


@tool
def list_memories_by_date(date_str: str) -> str:
    """按日列出记忆，便于精读某天内容。date_str 格式为 YYYY-MM-DD，例如 2025-02-26。"""
    return _list_memories_by_date(date_str)


TOOLS = [write_memory, search_memories, list_memories_by_date]
