# 自检说明

## 容器内 Ollama / 模型未加载时

若任务执行后**无输出**或**立即 [任务结束]**，多半是容器内调不到宿主机 Ollama 或模型未加载。

**在容器内执行：**

```bash
# 看宿主机 Ollama 是否可达、有哪些模型
curl -s http://host.docker.internal:11434/api/tags | head

# 若上面不通，检查环境变量（API 会用的地址）
echo $OLLAMA_BASE_URL
```

- 若 `curl` 无响应或报错：宿主机 Ollama 未开、或端口未对容器暴露（Docker 一般会用 `host.docker.internal`）。
- 若返回的 JSON 里没有你配置的模型（如 `qwen3:32b`）：在**宿主机**执行 `ollama pull qwen3:32b`，等拉取完成后再在容器里跑任务。

**最小复现（定位「模型返回为空」）**：不假定是超时，先区分是「无工具也空」还是「绑了 tools 才空」。在容器内执行：
```bash
cd /root/birthplace && conda activate birthplace && python test_ollama_minimal.py
```
脚本会：(1) 用当前配置的 base_url、model 发一条**不绑工具**的简单问题，打耗时和是否有内容；(2) 再发一条**绑一个占位工具**的同样问题，打耗时、是否有内容、是否有 tool_calls。根据输出判断是首次加载慢、超时，还是 bind_tools 下该模型返回格式导致空。

agent 现在会在调用失败或模型返回为空时打印明确错误（含 base_url、model 和异常信息），调度器终端里能看到。

---

## 监控 API 自检（宿主机前端故障时用）

## 前端会请求的接口

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/status` | 页面加载与点击「刷新」时调用，取待处理任务数、incoming 路径、是否有记忆目录 |
| POST | `/task` | 提交任务，body `{"text": "任务内容"}` |
| GET | `/memories?date=YYYY-MM-DD` | 按日列出记忆 |
| GET | `/memories?q=关键词` | 按问题 RAG 检索记忆 |

## 宿主机出现「Empty reply from server」时在容器内做的检查

**1. 确认 8000 是谁在监听**

```bash
# 进容器后
ss -tlnp | grep 8000
# 或
netstat -tlnp 2>/dev/null | grep 8000
```

期望：看到 `uvicorn` 或 `python` 在监听 `0.0.0.0:8000`。若是别的进程，先停掉再单独起 API。

**2. 必须在工作区根目录、用正确方式起 API**

```bash
cd /root/birthplace
conda activate birthplace
uvicorn api:app --host 0.0.0.0 --port 8000
```

不要用 `python api.py`（没有 if __name__ == "__main__" 起 uvicorn）。不要从别的目录跑 uvicorn，否则 `agent` 包找不到。

**3. 先在容器内测 API 是否正常回包**

```bash
curl -s http://127.0.0.1:8000/ping
# 期望：{"ok":true,"msg":"pong"}

curl -s http://127.0.0.1:8000/status
# 期望：JSON，含 pending_tasks、incoming_file 等
```

若 `/ping` 在容器内就无响应或报错，说明当前监听 8000 的不是这份 API 或 uvicorn 启动就挂了，需要看 uvicorn 所在终端的报错。若容器内 `/ping` 正常、宿主机 curl 仍 Empty reply，再检查端口映射与防火墙（宿主机是否真的连到该容器）。

**4. 宿主机测试（PowerShell 示例）**

```powershell
Invoke-RestMethod -Uri "http://localhost:8000/ping"
Invoke-RestMethod -Uri "http://localhost:8000/status"
```

若 8000 映射正确且容器内 API 正常，宿主机应能拿到相同 JSON。
