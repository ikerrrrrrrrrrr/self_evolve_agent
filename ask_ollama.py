#!/usr/bin/env python3
"""最小示例：用宿主机 Ollama 回答一个问题（容器内运行）"""
import json
import urllib.request
import urllib.error

OLLAMA_BASE = "http://host.docker.internal:11434"
MODEL = "qwen3:0.6b"  # 小模型，响应快；可改为 qwen3:32b
QUESTION = "用一句话回答：1+1 等于几？"

def main():
    url = f"{OLLAMA_BASE}/api/generate"
    body = json.dumps({
        "model": MODEL,
        "prompt": QUESTION,
        "stream": False,
    }).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST")
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode())
            answer = data.get("response", "").strip()
            print("问题:", QUESTION)
            print("回答:", answer)
    except urllib.error.URLError as e:
        print("请求失败:", e)
        raise SystemExit(1)

if __name__ == "__main__":
    main()
