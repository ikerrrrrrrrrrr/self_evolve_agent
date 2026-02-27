"""调度器主进程：轮询入队文件 → 必要时注入空闲任务 → 取任务 → subprocess 跑 agent.run。"""
import json
import subprocess
import sys
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from scheduler.config import load as load_config, get_workspace


# next_wake 合理范围：1 分钟～24 小时，避免误配置导致长时间不唤醒
NEXT_WAKE_MIN, NEXT_WAKE_MAX = 1, 1440


def read_last_result(workspace: Path) -> dict:
    """读取 agent_last_result.json，返回完整 payload（含 next_wake_minutes、stopped_reason）。"""
    path = workspace / "agent_last_result.json"
    if not path.exists():
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def read_last_result_next_wake(workspace: Path) -> Optional[int]:
    """读取 agent_last_result.json 中的 next_wake_minutes，并限制在合理范围内。"""
    data = read_last_result(workspace)
    n = data.get("next_wake_minutes")
    if n is None:
        return None
    try:
        n = int(n)
        return max(NEXT_WAKE_MIN, min(NEXT_WAKE_MAX, n))
    except Exception:
        return None


def run_one_task(workspace: Path, task_text: str) -> int:
    """执行一条任务：subprocess 调用 python -m agent.run \"task_text\"。返回子进程退出码。"""
    cmd = [sys.executable, "-m", "agent.run", task_text]
    try:
        r = subprocess.run(
            cmd,
            cwd=str(workspace),
            timeout=3600,
        )
        return r.returncode
    except subprocess.TimeoutExpired:
        return -1
    except Exception:
        return -2


def enqueue_one(task_text: str) -> None:
    """将一条用户任务追加到 incoming 文件（供调度器轮询到）。"""
    cfg = load_config()
    rel = cfg.get("incoming_file", "scheduler/incoming.txt")
    path = get_workspace() / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(task_text.strip() + "\n")
    print("已入队:", task_text[:60] + ("..." if len(task_text) > 60 else ""))


def main():
    if len(sys.argv) >= 2 and sys.argv[1] in ("--enqueue", "-e") and len(sys.argv) >= 3:
        enqueue_one(" ".join(sys.argv[2:]))
        return
    cfg = load_config()
    idle_interval = float(cfg.get("idle_interval_minutes", 30))
    idle_prompt = cfg.get("idle_prompt", "目前没有用户任务，请自行决定做什么。")
    poll_interval = int(cfg.get("poll_interval_seconds", 10))

    from scheduler.queue import TaskQueue
    queue = TaskQueue()

    workspace = get_workspace()
    incoming_rel = cfg.get("incoming_file", "scheduler/incoming.txt")
    incoming_path = workspace / incoming_rel
    incoming_path.parent.mkdir(parents=True, exist_ok=True)

    # 从「上一次任务结束」开始计时；next_wake 优先：若 agent 返回了 next_wake_minutes 则用其作为下次空闲等待间隔
    last_task_finished_at = 0.0
    last_next_wake_minutes: Optional[float] = None

    print("调度器已启动。用户任务请写入:", incoming_path)
    print("空闲间隔: 队列空且距上次任务结束 N 分钟后注入空闲任务（N 优先取 agent 输出的 next_wake_minutes，否则配置 idle_interval）。Ctrl+C 退出。")
    while True:
        try:
            queue.poll_incoming_file()
            queue.maybe_push_idle(idle_prompt, idle_interval, last_task_finished_at, last_next_wake_minutes)
            task = queue.pop()
            if task:
                text = task["text"]
                kind = "空闲" if task.get("is_idle") else "用户"
                t_start = time.time()
                ts_start = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
                print(f"\n[{kind}任务] 开始 {ts_start}  {text[:60]}{'...' if len(text) > 60 else ''}")
                code = run_one_task(workspace, text)
                last_task_finished_at = time.time()
                last_result = read_last_result(workspace)
                last_next_wake_minutes = read_last_result_next_wake(workspace)
                if last_next_wake_minutes is not None:
                    print(f"[next_wake] agent 请求 {last_next_wake_minutes} 分钟后唤醒", file=sys.stderr)
                stopped = last_result.get("stopped_reason") or ""
                if code == -1:
                    print("[本轮超时] 子进程执行超过调度器时间上限", file=sys.stderr)
                elif stopped == "max_rounds":
                    print("[本轮超轮] 达到工具调用轮数上限", file=sys.stderr)
                elif stopped == "timeout":
                    print("[本轮超时] 达到单次任务时间上限", file=sys.stderr)
                elapsed = last_task_finished_at - t_start
                ts_end = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
                if code != 0 and code not in (-1, -2):
                    print(f"子进程退出码: {code}")
                print(f"[任务结束] 结束 {ts_end}  耗时 {elapsed:.1f}s")
            else:
                time.sleep(poll_interval)
        except KeyboardInterrupt:
            print("\n调度器退出。")
            break
        except Exception as e:
            print("调度器异常:", e)
            time.sleep(poll_interval)


if __name__ == "__main__":
    main()
