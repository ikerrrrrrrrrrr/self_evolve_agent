"""记忆 RAG：扫描 memories/ 建 Chroma 索引，按问题检索、按日列出。"""
import json
import os
from pathlib import Path

from langchain_core.documents import Document
from langchain_community.vectorstores import Chroma
from langchain_ollama import OllamaEmbeddings

from agent.config import get_workspace, load_config_raw

WORKSPACE = get_workspace()
MEMORIES_ROOT = WORKSPACE / "memories"
CHROMA_DIR = MEMORIES_ROOT / ".chroma"
DEFAULT_EMBED_MODEL = "nomic-embed-text"


def _embeddings():
    cfg = load_config_raw()
    base_url = os.environ.get("OLLAMA_BASE_URL") or cfg.get("base_url", "http://host.docker.internal:11434")
    model = cfg.get("embed_model") or DEFAULT_EMBED_MODEL
    return OllamaEmbeddings(base_url=base_url, model=model)


def _collect_memory_docs():
    """扫描 memories/YYYY/MM/DD/*.json，返回 Document 列表。"""
    docs = []
    if not MEMORIES_ROOT.exists():
        return docs
    for path in sorted(MEMORIES_ROOT.rglob("*.json")):
        if path.name.startswith("."):
            continue
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            content = data.get("answer_or_content", "") or data.get("summary", "") or ""
            if not content.strip():
                content = data.get("task_or_question", "")
            parts = path.relative_to(MEMORIES_ROOT).parts  # YYYY, MM, DD
            date_str = "/".join(parts[:3]) if len(parts) >= 3 else ""
            docs.append(Document(
                page_content=content,
                metadata={"path": str(path), "date": date_str, "type": data.get("type", ""), "created_at": data.get("created_at", "")},
            ))
        except Exception:
            continue
    return docs


def _get_vectorstore():
    """获取或创建 Chroma 向量库（惰性建索引）。"""
    docs = _collect_memory_docs()
    if not docs:
        raise ValueError("暂无记忆可检索")
    CHROMA_DIR.mkdir(parents=True, exist_ok=True)
    try:
        emb = _embeddings()
    except Exception as e:
        raise RuntimeError(f"初始化 embedding 失败（需宿主机 Ollama 拉取 embedding 模型，如 ollama pull {DEFAULT_EMBED_MODEL}）: {e}") from e
    return Chroma.from_documents(
        documents=docs,
        embedding=emb,
        persist_directory=str(CHROMA_DIR),
        collection_name="memories",
    )


def search_memories(query: str, k: int = 5) -> str:
    """按问题检索记忆，返回最相关的 k 条（内容摘要与路径）。"""
    if not query or not query.strip():
        return "请提供查询内容。"
    if not MEMORIES_ROOT.exists() or not any(MEMORIES_ROOT.rglob("*.json")):
        return "暂无记忆可检索。"
    try:
        vs = _get_vectorstore()
        results = vs.similarity_search(query.strip(), k=k)
    except Exception as e:
        return f"检索失败: {e}"
    if not results:
        return "未找到相关记忆。"
    lines = []
    for i, doc in enumerate(results, 1):
        meta = doc.metadata
        lines.append(f"[{i}] ({meta.get('date', '')}) {meta.get('type', '')}\n{doc.page_content[:300]}{'...' if len(doc.page_content) > 300 else ''}\n路径: {meta.get('path', '')}")
    return "\n\n".join(lines)


def list_memories_by_date(date_str: str) -> str:
    """按日列出记忆，date_str 格式 YYYY-MM-DD。返回该日记忆文件列表与简要信息。"""
    date_str = (date_str or "").strip()
    if len(date_str) != 10 or date_str[4] != "-" or date_str[7] != "-":
        return "日期格式须为 YYYY-MM-DD，例如 2025-02-26"
    parts = date_str.split("-")
    day_dir = MEMORIES_ROOT / parts[0] / parts[1] / parts[2]
    if not day_dir.exists():
        return f"该日暂无记忆: {date_str}"
    entries = []
    for path in sorted(day_dir.glob("*.json")):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            summary = data.get("summary", "") or data.get("answer_or_content", "")[:80]
            entries.append(f"  {path.name}  type={data.get('type', '')}  {summary}...")
        except Exception:
            entries.append(f"  {path.name}")
    return "\n".join(entries) if entries else f"该日暂无记忆: {date_str}"
