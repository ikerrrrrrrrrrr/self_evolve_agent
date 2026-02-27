"""
反思与策略沉淀（ACE 风格）：任务结束后分析 trace，生成 1～3 条策略/教训，写入 Skillbook；
下次执行前将 Skillbook 注入 system，策略由流程更新而非塞进固定提示词。
"""
import os
import sys
from pathlib import Path

from agent.config import get_workspace, load_config

from agent.config import get_workspace, load_config

SKILLBOOK_FILENAME = "skillbook.txt"
MAX_SKILLBOOK_LINES = 50  # 最多保留条数，超出时删最旧


def get_skillbook_path() -> Path:
    return get_workspace() / SKILLBOOK_FILENAME


def load_skillbook() -> str:
    """读取 Skillbook 内容，供 run_agent 注入 system。"""
    path = get_skillbook_path()
    if not path.exists():
        return ""
    try:
        return path.read_text(encoding="utf-8").strip()
    except Exception:
        return ""


def _trace_summary(trace: list, max_turns: int = 12) -> str:
    """从 trace 生成简短摘要（工具名 + 结果首行），供 Reflector 使用。"""
    lines = []
    for i, turn in enumerate(trace[-max_turns:] if len(trace) > max_turns else trace):
        if not isinstance(turn, dict):
            continue
        role = turn.get("role", "")
        cause = turn.get("cause_by", "")
        content = (turn.get("content") or "").strip()
        if role == "assistant" and cause:
            lines.append(f"调用 {cause}")
        elif role == "tool":
            first_line = content.split("\n")[0][:120] if content else ""
            lines.append(f"  结果: {first_line}")
    return "\n".join(lines) if lines else "（无工具调用）"


def reflect_after_trace(trace: list, final_answer: str) -> None:
    """任务结束后反思：用 LLM 分析 trace 与 final_answer，产出 1～3 条策略/教训，追加到 Skillbook。"""
    summary = _trace_summary(trace)
    prompt = (
        "根据以下「执行摘要」与「最终回答」，提炼 1～3 条策略或教训（例如：写代码后必须用 run_python_code 跑通再总结；先 read_file 再改配置）。"
        "每条一行，不要编号不要解释，只输出策略内容。若没有可提炼的则输出「无」。\n\n"
        "执行摘要：\n" + summary + "\n\n最终回答（前 300 字）：\n" + (final_answer[:300] if final_answer else "（无）")
    )
    try:
        from langchain_core.messages import HumanMessage, SystemMessage
        from langchain_ollama import ChatOllama
        cfg = load_config()
        base_url = os.environ.get("OLLAMA_BASE_URL") or cfg.get("base_url", "http://host.docker.internal:11434")
        model = cfg.get("model", "qwen3:32b")
        timeout = int(cfg.get("request_timeout_seconds", 300))
        llm = ChatOllama(model=model, base_url=base_url, temperature=0.2, request_timeout=timeout)
        response = llm.invoke([
            SystemMessage(content="你只输出策略或教训，每条一行；若无则输出「无」。"),
            HumanMessage(content=prompt),
        ])
        text = (response.content or "").strip()
        if not text or "无" == text.strip():
            return
        strategies = [ln.strip() for ln in text.split("\n") if ln.strip() and ln.strip() != "无"][:3]
        if not strategies:
            return
        path = get_skillbook_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        existing = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        for s in strategies:
            existing.append("策略：" + s)
        # 保留最近 MAX_SKILLBOOK_LINES 条
        if len(existing) > MAX_SKILLBOOK_LINES:
            existing = existing[-MAX_SKILLBOOK_LINES:]
        path.write_text("\n".join(existing), encoding="utf-8")
        print(f"[Reflector] 已写入 {len(strategies)} 条策略到 Skillbook", file=sys.stderr)
    except Exception as e:
        print(f"[Reflector] 反思或写入 Skillbook 失败: {e}", file=sys.stderr)
