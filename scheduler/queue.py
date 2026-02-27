"""FIFO 任务队列：内存队列 + 从文件读取待入队任务（用户任务）。"""
import time
from pathlib import Path
from typing import Optional

from scheduler.config import load as load_config, get_workspace


class TaskQueue:
    """单 FIFO 队列；任务为字符串；支持从文件轮询入队。"""
    def __init__(self):
        self._q: list[dict] = []  # [{"text": str, "is_idle": bool}, ...]
        self._workspace = get_workspace()

    def push_user_task(self, text: str) -> None:
        text = (text or "").strip()
        if text:
            self._q.append({"text": text, "is_idle": False})

    def push_idle_task(self, prompt: str) -> None:
        self._q.append({"text": prompt, "is_idle": True})

    def pop(self) -> Optional[dict]:
        if not self._q:
            return None
        return self._q.pop(0)

    def is_empty(self) -> bool:
        return len(self._q) == 0

    def maybe_push_idle(
        self,
        idle_prompt: str,
        interval_minutes: float,
        last_task_finished_at: Optional[float] = None,
        last_next_wake_minutes: Optional[float] = None,
    ) -> bool:
        """若队列空且距「上一次任务结束」已过 interval_minutes，则注入一条空闲任务。
        last_next_wake_minutes：若不为 None，优先用其作为本次等待间隔（next_wake 优先于配置的 idle_interval）。
        last_task_finished_at：上次任务结束的时间戳；启动后未执行过任务时传 0 或 None。"""
        if not self.is_empty():
            return False
        interval = (last_next_wake_minutes if last_next_wake_minutes is not None else interval_minutes)
        now = time.time()
        since = now - (last_task_finished_at or 0)
        if since < interval * 60:
            return False
        # 注入「你刚睡了 N 分钟」供 agent 延续感
        suffix = ("（你刚睡了 %d 分钟。）" % round(interval)) if interval > 0 else ""
        self.push_idle_task(idle_prompt + suffix)
        return True

    def poll_incoming_file(self) -> int:
        """从配置的 incoming 文件读取行，每行一条用户任务入队；清空文件。返回本次入队数量。"""
        cfg = load_config()
        rel = cfg.get("incoming_file", "scheduler/incoming.txt")
        path = Path(rel) if Path(rel).is_absolute() else (self._workspace / rel)
        if not path.exists():
            return 0
        try:
            with open(path, "r", encoding="utf-8") as f:
                lines = [ln.strip() for ln in f.readlines() if ln.strip()]
        except Exception:
            return 0
        for line in lines:
            self.push_user_task(line)
        if lines:
            try:
                path.write_text("", encoding="utf-8")
            except Exception:
                pass
        return len(lines)
