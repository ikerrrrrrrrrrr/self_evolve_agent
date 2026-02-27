"""Agent 主循环：Ollama + 工具调用，支持多轮 tool_calls 直至返回最终回答。

多阶段路由（7.6）：空闲分支下「任务提出」阶段输出 = 执行阶段 user_input；trace 消息带 cause_by/sent_from，供 Reflector/下游消费。"""
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Tuple

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_ollama import ChatOllama

from agent.config import load_config, load_system_prompt, get_workspace
from agent.messages import ai_message, tool_response_message
from agent.state import load_state, format_state_for_prompt, update_state_from_trace, get_next_task, decay_needs, save_state
from agent.reflect import reflect_after_trace, load_skillbook
from agent.tools import get_tools

# 解析「暂时无事可做」时 agent 输出的下次唤醒分钟数。格式：IDLE: next_wake_minutes=N 或 next_wake_minutes=N
IDLE_PATTERN = re.compile(r"(?:IDLE:\s*)?next_wake_minutes\s*=\s*(\d+)", re.IGNORECASE)


def _tool_by_name(tools):
    return {t.name: t for t in tools}


def _get_recent_memories_summary(max_entries: int = 10) -> str:
    """从 memories/ 下最近若干条 task_trace 生成「近期经历」摘要，供每次调用前注入，让 agent 有延续感。"""
    workspace = get_workspace()
    memories_root = workspace / "memories"
    if not memories_root.exists():
        return "（暂无近期记录）"
    paths = list(memories_root.rglob("*_task_trace.json"))
    # 按路径名排序，文件名含日期时间，降序=最近在前
    paths.sort(key=lambda p: p.name, reverse=True)
    lines = []
    for path in paths[:max_entries]:
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            user_input = (data.get("user_input") or "").strip()[:80]
            final = (data.get("final_answer") or "").strip()
            final_short = (final[:120] + "…") if len(final) > 120 else final
            ts = (data.get("started_at") or "")[:19].replace("T", " ")
            if not ts:
                ts = path.stem.replace("_task_trace", "").replace("_", " ")[:15]
            lines.append(f"- [{ts}] 用户：{user_input} → 你：{final_short}")
        except Exception:
            continue
    if not lines:
        return "（暂无近期记录）"
    return "\n".join(lines)


def _check_wrote_code_without_run(trace: list) -> bool:
    """检测 trace 中是否出现「写了代码但未调用 run_python_code」：assistant 有代码块且无 run_python_code 工具调用。"""
    has_code_block = False
    has_run_python = False
    for turn in trace:
        if not isinstance(turn, dict):
            continue
        content = (turn.get("content") or "").strip()
        cause = turn.get("cause_by") or ""
        if turn.get("role") == "assistant" and ("```" in content or "run_python_code" in content):
            has_code_block = True
        if cause == "run_python_code":
            has_run_python = True
    return has_code_block and not has_run_python


def _set_remind_run_code() -> None:
    """标记下一轮需提醒「写了代码未运行」。"""
    path = get_workspace() / "remind_run_code.txt"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("1", encoding="utf-8")
    except Exception:
        pass


def _consume_remind_run_code() -> bool:
    """若存在「写了代码未运行」提醒则返回 True 并删除标记文件；否则返回 False。"""
    path = get_workspace() / "remind_run_code.txt"
    if not path.exists():
        return False
    try:
        path.unlink()
        return True
    except Exception:
        return True


def _write_task_trace(user_input: str, trace: list, final_answer: str, started_at: str, finished_at: str) -> None:
    """将本次任务的完整 trace（消息结构：content, cause_by, sent_from 等）写入 memories/年/月/日/。"""
    workspace = get_workspace()
    now = datetime.now(timezone.utc)
    day_dir = workspace / "memories" / now.strftime("%Y") / now.strftime("%m") / now.strftime("%d")
    day_dir.mkdir(parents=True, exist_ok=True)
    ts = now.strftime("%Y%m%d_%H%M%S")
    path = day_dir / f"{ts}_task_trace.json"
    payload = {
        "type": "task_trace",
        "started_at": started_at,
        "finished_at": finished_at,
        "user_input": user_input,
        "turns": trace,
        "final_answer": final_answer,
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"[记忆] 已写入完整 trace: {path}", file=sys.stderr)
    update_state_from_trace(trace, final_answer)
    reflect_after_trace(trace, final_answer)
    if _check_wrote_code_without_run(trace):
        _set_remind_run_code()
        print("[强制验证] 检测到写了代码但未调用 run_python_code，下一轮将提醒", file=sys.stderr)


def _write_last_result(
    final_answer: str,
    next_wake_minutes: Optional[int],
    stopped_reason: Optional[str] = None,
) -> None:
    """写入 agent_last_result.json 供调度器读取 next_wake 与停止原因（超轮/超时等）。"""
    path = get_workspace() / "agent_last_result.json"
    payload = {
        "final_answer": final_answer,
        "next_wake_minutes": next_wake_minutes,
        "stopped_reason": stopped_reason,
    }
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)
    except Exception as e:
        print(f"[警告] 写入 agent_last_result.json 失败: {e}", file=sys.stderr)


def propose_one_task() -> Optional[str]:
    """双阶段-任务提出：一次 LLM 调用，只产出一条任务描述，不调工具。供空闲分支在执行前调用。"""
    cfg = load_config()
    base_url = os.environ.get("OLLAMA_BASE_URL") or cfg.get("base_url", "http://host.docker.internal:11434")
    model = cfg.get("model", "qwen3:32b")
    request_timeout = int(cfg.get("request_timeout_seconds", 300))
    system_prompt = load_system_prompt()
    recent = _get_recent_memories_summary(max_entries=int(cfg.get("recent_memories_entries", 10)))
    state_block = format_state_for_prompt(load_state())
    instruction = (
        "你只做一件事：根据上述「近期经历」和「当前状态」，输出「本轮唯一要做的任务」的一句话描述。"
        "不要调用任何工具，不要解释，只输出这一条任务描述。例如：用 run_python_code 写一个 MNIST 数据加载并打印 shape。"
    )
    messages = [
        SystemMessage(content=system_prompt),
        SystemMessage(content="你最近的经历摘要：\n" + recent),
        SystemMessage(content="当前状态：\n" + state_block),
        HumanMessage(content=instruction),
    ]
    try:
        llm = ChatOllama(model=model, base_url=base_url, temperature=0.3, request_timeout=request_timeout)
        response = llm.invoke(messages)
        content = (response.content or "").strip()
        return content if content else None
    except Exception as e:
        print(f"[任务提出] LLM 调用失败: {e}", file=sys.stderr)
        return None


def _parse_next_wake(content: str) -> Optional[int]:
    """从 LLM 文本中解析 next_wake_minutes。"""
    if not content:
        return None
    m = IDLE_PATTERN.search(content)
    return int(m.group(1)) if m else None


# 单条消息内容最大长度（供前端 debug 用，避免过大）
_DEBUG_MSG_MAX = 8000


def _serialize_messages_for_debug(messages: list) -> str:
    """将发给 LLM 的 messages 序列化为可读字符串；工具返回以「已省略」代替，便于前端只展示提示词与 LLM 输出。"""
    parts = []
    for m in messages:
        role = "unknown"
        if isinstance(m, SystemMessage):
            role = "system"
        elif isinstance(m, HumanMessage):
            role = "human"
        elif isinstance(m, AIMessage):
            role = "assistant"
        elif isinstance(m, ToolMessage):
            parts.append("[tool] (工具返回，已省略)")
            continue
        content = (getattr(m, "content", None) or "").strip()
        if len(content) > _DEBUG_MSG_MAX:
            content = content[:_DEBUG_MSG_MAX] + "\n…(已截断)"
        parts.append(f"[{role}]\n{content}")
    return "\n\n".join(parts)


def _write_llm_debug(user_input: str, started_at: str, turns: list) -> None:
    """写入 last_llm_debug.json 供前端/API 展示 LLM 输入与输出（含 thinking/reasoning），工具输出不展示。"""
    path = get_workspace() / "last_llm_debug.json"
    payload = {
        "user_input": user_input,
        "started_at": started_at,
        "turns": turns,
    }
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"[警告] 写入 last_llm_debug.json 失败: {e}", file=sys.stderr)


def run_agent(user_input: str, *, max_tool_rounds: int = None) -> Tuple[str, Optional[int]]:
    """跑一轮 agent：加载配置与系统提示词，调用 Ollama，执行工具直到无 tool_calls 或达到轮数/时间上限。
    返回 (final_answer, next_wake_minutes)。next_wake_minutes 为 agent 声明的下次唤醒分钟数（仅当输出 IDLE 时有效）。"""
    started_at = datetime.now(timezone.utc).isoformat()
    started_at_ts = datetime.now(timezone.utc).timestamp()
    trace: list = []
    debug_turns: list = []

    cfg = load_config()
    max_tool_rounds = max_tool_rounds if max_tool_rounds is not None else int(cfg.get("max_tool_rounds", 20))
    max_task_seconds = int(cfg.get("max_task_seconds", 0))
    base_url = os.environ.get("OLLAMA_BASE_URL") or cfg.get("base_url", "http://host.docker.internal:11434")
    model = cfg.get("model", "qwen3:32b")
    system_prompt = load_system_prompt()
    tools = get_tools()
    tool_map = _tool_by_name(tools)

    # 32b 等大模型首次加载到显卡可能需约 1 分钟，超时设长一些避免被截断
    request_timeout = int(cfg.get("request_timeout_seconds", 300))
    try:
        llm = ChatOllama(
            model=model,
            base_url=base_url,
            temperature=0.2,
            request_timeout=request_timeout,
        ).bind_tools(tools)
    except Exception as e:
        msg = f"[Ollama 初始化失败] base_url={base_url} model={model} 错误: {e}"
        print(msg, file=sys.stderr)
        finished_at = datetime.now(timezone.utc).isoformat()
        _write_task_trace(user_input, trace, msg, started_at, finished_at)
        _write_last_result(msg, None)
        _write_llm_debug(user_input, started_at, debug_turns)
        return (msg, None)

    # 需求衰减（每轮醒来）：客观更新，不依赖 LLM 自报
    state_at_wake = load_state()
    decay_needs(state_at_wake)
    save_state(state_at_wake)
    # 近期经历 + 当前状态（目标/待办/需求/技能），行为由状态驱动
    recent = _get_recent_memories_summary(max_entries=int(cfg.get("recent_memories_entries", 10)))
    recent_block = "你最近的经历摘要（供你延续感，知道之前做了啥）：\n" + recent
    state_block = "当前状态（请根据目标与待办决定本轮做什么；可用 read_agent_state/update_agent_state 查看与更新）：\n" + format_state_for_prompt(load_state())
    idle_instruction = (
        "若暂时无事可做，请在一行输出 IDLE: next_wake_minutes=N（N 为下次希望被唤醒的分钟数，如 5 或 30）。"
    )
    tool_group_instruction = (
        "工具分组与约束：只读类（read_file, list_dir, search_memories, list_memories_by_date, read_agent_state）；"
        "执行类（run_cmd, run_python_code, web_research）；写配置/写文件类（write_file, update_system_prompt, update_agent_config, update_agent_state, write_memory）。"
        "凡涉及改提示词或配置，必须先 read_file 再决定是否 update。写代码后必须用 run_python_code 执行并以运行结果为准。"
    )
    conda_and_wait_instruction = (
        "【Conda 与长时间操作】（动环境或装 pip 包时必读，最高优先级）\n"
        "1. 禁止在 base 内操作。动环境或装包前必须先确认当前环境：run_cmd 执行 conda info 或 echo $CONDA_DEFAULT_ENV；若当前是 base，必须先 conda activate 到非 base 环境再操作。\n"
        "2. 看现有环境再决定：run_cmd 执行 conda env list，根据环境名判断是否有适合本任务的（如已有 py38、pytorch 等）；有则激活使用，满足不了再新建。\n"
        "3. 新建环境与装包：conda create -n 新环境名 python=3.x，再在「同一条」run_cmd 里先激活再装包（因每条 run_cmd 是独立 shell），例如 run_cmd(\"source $(conda info --base)/etc/profile.d/conda.sh && conda activate 新环境名 && pip install torch torchvision\")。单条 run_cmd 的等待时间由配置 run_cmd_timeout_seconds 控制（默认 600 秒），可在 agent_config.json 中改为 900、3600 等，这样装大包或训练可直接等完成，不必用后台+next_wake。若仍用「先启动再 next_wake」：下次醒来时没有「上一个 terminal」可看；检查方式是在同一 conda 环境下重新执行一条检查命令（如 source ... && conda activate 环境名 && pip show torch 或 python -c 'import torch'），根据这条命令的输出来判断是否安装/训练完成。\n"
        "4. 若代码依赖某 conda 环境（如已装 torch 的环境）：run_python_code 使用的是默认 Python，可能不是该环境。请用 run_cmd 在同一条命令内 activate 后执行 python，例如 run_cmd(\"source $(conda info --base)/etc/profile.d/conda.sh && conda activate 环境名 && python -c 'import torch; print(torch.__version__)'\") 或运行 .py 文件。"
    )
    # 双阶段（7.1）：空闲时先取「一条任务」再执行；用户任务直连执行
    _is_idle_task = (
        user_input.strip().startswith("IDLE_TASK")
        or "目前没有用户任务" in user_input
    )
    if _is_idle_task:
        task = get_next_task()
        if not task:
            task = propose_one_task()
        if task:
            user_input = task
            print(f"[双阶段] 本轮执行任务：{task[:80]}{'...' if len(task) > 80 else ''}", file=sys.stderr)
    # 用户任务强约束：非空闲任务时注入，禁止跑题，必须围绕任务写代码并跑通（见 dev/gap_与建议项目对照.md）
    user_task_block = ""
    if not _is_idle_task:
        user_task_block = (
            "【当前用户任务（必须优先完成）】下一句是用户的本轮任务。要求：围绕该任务执行；若需写代码则用 run_python_code 编写并运行直到有明确结果；不要转而做无关的 web_research 或其它事；完成后再总结。"
        )
    messages = [
        SystemMessage(content=system_prompt),
        SystemMessage(content=recent_block),
        SystemMessage(content=state_block),
        SystemMessage(content=tool_group_instruction),
        SystemMessage(content=conda_and_wait_instruction),
        SystemMessage(content=idle_instruction),
    ]
    skillbook = load_skillbook()
    if skillbook:
        messages.append(SystemMessage(content="以下为从过往执行中沉淀的策略，供你参考：\n" + skillbook))
    if _consume_remind_run_code():
        messages.append(SystemMessage(content="【提醒】上一轮你写了代码但未用 run_python_code 执行验证，请先运行再总结。"))
    if user_task_block:
        messages.append(SystemMessage(content=user_task_block))
    messages.append(HumanMessage(content=user_input))
    round_count = 0
    while round_count < max_tool_rounds:
        if max_task_seconds > 0:
            elapsed = datetime.now(timezone.utc).timestamp() - started_at_ts
            if elapsed >= max_task_seconds:
                final_msg = f"达到单次任务时间上限（{max_task_seconds}s），已停止。"
                finished_at = datetime.now(timezone.utc).isoformat()
                _write_task_trace(user_input, trace, final_msg, started_at, finished_at)
                _write_last_result(final_msg, None, stopped_reason="timeout")
                _write_llm_debug(user_input, started_at, debug_turns)
                return (final_msg, None)
        round_count += 1
        try:
            response: AIMessage = llm.invoke(messages)
        except Exception as e:
            msg = f"[Ollama 调用失败] 请确认宿主机 Ollama 已启动、模型 {model} 已拉取，且容器能访问 {base_url}。错误: {e}"
            print(msg, file=sys.stderr)
            finished_at = datetime.now(timezone.utc).isoformat()
            _write_task_trace(user_input, trace, msg, started_at, finished_at)
            _write_last_result(msg, None)
            _write_llm_debug(user_input, started_at, debug_turns)
            return (msg, None)
        # 调试：LLM 本轮输出与 thinking
        content = (response.content or "").strip()
        extra = getattr(response, "additional_kwargs", None) or {}
        reasoning = extra.get("reasoning") or extra.get("thinking") or extra.get("reasoning_content") or ""
        print(f"[LLM 轮{round_count}] {datetime.now(timezone.utc).strftime('%H:%M:%S')} 内容长度={len(content)}", file=sys.stderr)
        if content:
            print(f"  内容(前500字): {content[:500]}{'...' if len(content) > 500 else ''}", file=sys.stderr)
        if reasoning:
            print(f"  thinking/reasoning(前500字): {reasoning[:500]}{'...' if len(reasoning) > 500 else ''}", file=sys.stderr)
        tcs = getattr(response, "tool_calls", None) or []
        if tcs:
            print(f"  tool_calls: {[getattr(t, 'name', t.get('name') if isinstance(t, dict) else '?') for t in tcs]}", file=sys.stderr)
        tool_calls_ser = [
            {"name": getattr(t, "name", t.get("name") if isinstance(t, dict) else ""), "args": getattr(t, "args", t.get("args") if isinstance(t, dict) else {})}
            for t in tcs
        ]
        trace.append(ai_message(content, round_count, reasoning, tool_calls_ser).to_trace_dict())
        debug_turns.append({
            "round": round_count,
            "input": _serialize_messages_for_debug(messages),
            "output_content": content,
            "output_reasoning": reasoning,
        })
        if not tcs:
            out = content
            if not out:
                final_msg = "[模型返回为空] 请检查宿主机 Ollama 是否已加载模型、或尝试换模型/重启 Ollama。"
                finished_at = datetime.now(timezone.utc).isoformat()
                _write_task_trace(user_input, trace, final_msg, started_at, finished_at)
                _write_last_result(final_msg, None)
                _write_llm_debug(user_input, started_at, debug_turns)
                return (final_msg, None)
            next_wake = _parse_next_wake(out)
            finished_at = datetime.now(timezone.utc).isoformat()
            _write_task_trace(user_input, trace, out, started_at, finished_at)
            _write_last_result(out, next_wake)
            _write_llm_debug(user_input, started_at, debug_turns)
            return (out, next_wake)
        messages.append(response)
        for tc in tcs:
            _d = tc if isinstance(tc, dict) else {"name": getattr(tc, "name", ""), "args": getattr(tc, "args", {}), "id": getattr(tc, "id", "")}
            name = _d.get("name", "")
            args = _d.get("args") or {}
            tool_id = _d.get("id", "")
            if name not in tool_map:
                content = f"未知工具: {name}"
                messages.append(ToolMessage(content=content, tool_call_id=tool_id))
                trace.append(tool_response_message(name, content, round_count).to_trace_dict())
                print(f"[工具] {name} -> 未知", file=sys.stderr)
                continue
            try:
                out = tool_map[name].invoke(args)
                content = out if isinstance(out, str) else str(out)
            except Exception as e:
                content = f"工具执行异常: {e}"
            messages.append(ToolMessage(content=content, tool_call_id=tool_id))
            trace.append(tool_response_message(name, content, round_count).to_trace_dict())
            print(f"[工具] {name} -> 结果长度={len(content)}", file=sys.stderr)
    final_msg = "达到工具调用轮数上限，未得到最终回答。请简化任务或重试。"
    finished_at = datetime.now(timezone.utc).isoformat()
    _write_task_trace(user_input, trace, final_msg, started_at, finished_at)
    _write_last_result(final_msg, None, stopped_reason="max_rounds")
    _write_llm_debug(user_input, started_at, debug_turns)
    return (final_msg, None)


def main():
    import sys
    if len(sys.argv) > 1:
        query = " ".join(sys.argv[1:])
        if query.strip() in ("-i", "--interactive"):
            print("交互模式：输入任务或问题，空行结束。输入 quit 退出。")
            while True:
                try:
                    line = input("\n> ").strip()
                    if not line:
                        continue
                    if line.lower() in ("quit", "exit", "q"):
                        break
                    answer, _ = run_agent(line)
                    print(answer)
                except (EOFError, KeyboardInterrupt):
                    break
        else:
            answer, _ = run_agent(query)
            print(answer if answer else "[无输出]")
    else:
        print("用法: python -m agent.run \"你的问题或任务\"")
        print("     python -m agent.run --interactive   # 交互模式")
        print("示例: python -m agent.run \"列出当前目录并读 README.md 前 3 行\"")
        sys.exit(0)


if __name__ == "__main__":
    main()
