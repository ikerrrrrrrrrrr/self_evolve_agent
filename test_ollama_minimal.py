#!/usr/bin/env python3
"""
最小复现：用与 agent 相同的 base_url、model 调 Ollama，不绑工具。
用于确认：是「首次加载慢/超时」还是「绑了 tools 后返回空」等问题。
运行：在容器内 cd /root/birthplace && conda activate birthplace && python test_ollama_minimal.py
"""
import os
import time

from agent.config import load_config

cfg = load_config()
base_url = os.environ.get("OLLAMA_BASE_URL") or cfg.get("base_url", "http://host.docker.internal:11434")
model = cfg.get("model", "qwen3:32b")

print("base_url:", base_url)
print("model:", model)
print("---")

# 测试 1：不绑工具，简单一问
from langchain_ollama import ChatOllama
from langchain_core.messages import HumanMessage

llm = ChatOllama(model=model, base_url=base_url, temperature=0.2)
t0 = time.time()
try:
    msg = llm.invoke([HumanMessage(content="用一句话说 1+1 等于几。")])
    elapsed = time.time() - t0
    content = (msg.content or "").strip()
    print(f"[测试1 无工具] 耗时 {elapsed:.1f}s  有内容: {bool(content)}  len={len(content)}")
    print(f"内容前200字: {repr(content[:200])}")
    if not content:
        print("→ 无工具也返回空，可能是首次加载未完成或超时，可再跑一次或延长等待。")
except Exception as e:
    print(f"[测试1 无工具] 异常 {time.time()-t0:.1f}s: {e}")

print("---")

# 测试 2：绑一个简单工具，看是否仍能拿到最终文字
from langchain_core.tools import tool

@tool
def dummy(s: str) -> str:
    """占位工具。"""
    return "ok"

llm2 = ChatOllama(model=model, base_url=base_url, temperature=0.2).bind_tools([dummy])
t0 = time.time()
try:
    msg = llm2.invoke([HumanMessage(content="用一句话说 1+1 等于几，不要用任何工具。")])
    elapsed = time.time() - t0
    content = (msg.content or "").strip()
    tc = getattr(msg, "tool_calls", None) or []
    print(f"[测试2 绑工具] 耗时 {elapsed:.1f}s  有内容: {bool(content)}  tool_calls数: {len(tc)}")
    print(f"内容前200字: {repr(content[:200])}")
    if not content and not tc:
        print("→ 绑工具后返回空且无 tool_calls，可能是该模型在 bind_tools 下行为不同。")
except Exception as e:
    print(f"[测试2 绑工具] 异常 {time.time()-t0:.1f}s: {e}")

print("--- done ---")
