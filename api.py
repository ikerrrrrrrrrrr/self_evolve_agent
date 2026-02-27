"""监控 API：提交任务、任务状态、记忆列表/检索。宿主机通过此 API 与容器内 agent 交互。"""
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

# 工作区与调度器配置（与 scheduler 一致）
WORKSPACE = Path(os.environ.get("WORKSPACE", os.environ.get("AGENT_WORKSPACE", "")) or str(Path(__file__).resolve().parent))
try:
    import json
    cfg_path = WORKSPACE / "scheduler_config.json"
    if cfg_path.exists():
        with open(cfg_path, "r", encoding="utf-8") as f:
            SCHEDULER_CFG = json.load(f)
    else:
        SCHEDULER_CFG = {"incoming_file": "scheduler/incoming.txt"}
except Exception:
    SCHEDULER_CFG = {"incoming_file": "scheduler/incoming.txt"}

INCOMING_PATH = WORKSPACE / SCHEDULER_CFG.get("incoming_file", "scheduler/incoming.txt")
MEMORIES_ROOT = WORKSPACE / "memories"

app = FastAPI(title="Birthplace Agent API", description="提交任务、查状态、查记忆")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=False, allow_methods=["*"], allow_headers=["*"])


@app.get("/ping")
def ping():
    """最轻量健康检查：不依赖工作区文件、不 import agent。宿主机/容器内都可先测此接口确认 API 进程正常。"""
    return {"ok": True, "msg": "pong"}


class TaskIn(BaseModel):
    text: str


@app.post("/task")
def enqueue_task(task: TaskIn):
    """提交一条用户任务到队列（写入 incoming 文件，由调度器轮询）。"""
    text = (task.text or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="text 不能为空")
    INCOMING_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(INCOMING_PATH, "a", encoding="utf-8") as f:
        f.write(text + "\n")
    return {"ok": True, "message": "已入队"}


@app.get("/status")
def status():
    """当前状态：待处理任务数（incoming 文件行数）、记忆目录是否存在。"""
    pending = 0
    if INCOMING_PATH.exists():
        with open(INCOMING_PATH, "r", encoding="utf-8") as f:
            pending = sum(1 for ln in f if ln.strip())
    return {
        "pending_tasks": pending,
        "incoming_file": str(INCOMING_PATH),
        "memories_exists": MEMORIES_ROOT.exists(),
    }


@app.get("/memories")
def memories(date: str | None = None, q: str | None = None, k: int = 5):
    """记忆：按日列出（date=YYYY-MM-DD）或按问题检索（q=...）。"""
    if date:
        from agent.memory_rag import list_memories_by_date
        return {"mode": "date", "date": date, "content": list_memories_by_date(date)}
    if q:
        from agent.memory_rag import search_memories
        return {"mode": "search", "query": q, "content": search_memories(q, k=k)}
    return {"mode": "none", "hint": "请提供 date=YYYY-MM-DD 或 q=查询内容"}


@app.get("/debug/llm")
def debug_llm():
    """最近一次运行的 LLM 输入（提示词）与输出（content + thinking/reasoning），供前端 debug 展示。工具输出不包含。"""
    path = WORKSPACE / "last_llm_debug.json"
    if not path.exists():
        return {"user_input": "", "started_at": "", "turns": []}
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"user_input": "", "started_at": "", "turns": []}


@app.get("/")
def root():
    return {
        "service": "birthplace-agent-api",
        "endpoints": ["GET /ping", "POST /task", "GET /status", "GET /memories", "GET /debug/llm"],
    }
