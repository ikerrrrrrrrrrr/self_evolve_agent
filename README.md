# Agent 开发环境说明（容器内）

本文档描述当前工作区的环境与约定，供在本环境中开发或运行 Agent 时参考。**产品定位**：自主生命优先、完成任务为辅的常驻 Agent——像住在容器里的「人」，无用户任务时自选做事（查新、反思、回顾记忆等），有任务时优先完成。

---

## 一、环境概览

- **类型**：Linux 容器（GPU 透传）。
- **工作区**：当前目录即工作区根目录（通常挂载为 `/workspace` 或 `/root/birthplace`），**所有持久化产出应只写在此目录下**。
- **Python**：Conda 已安装；推荐使用环境 **birthplace**（`conda activate birthplace`），Agent 依赖已写入 `requirements-agent.txt`。
- **GPU**：宿主机显卡已透传，容器内可用（如 `nvidia-smi` 可见）。
- **推理**：通过 HTTP 调用外部 Ollama 服务，不在此容器内部署模型。

---

## 二、Ollama 调用方式

- **Base URL**：`http://host.docker.internal:11434`  
  （若环境变量 `OLLAMA_BASE_URL` 已设置，则优先使用该值。）
- **用途**：对话/生成类任务均通过该地址访问 Ollama API。
- **自检**：
  ```bash
  curl -s "http://host.docker.internal:11434/api/tags" | head
  ```
  能返回模型列表即表示连通。
- **示例脚本**：`ask_ollama.py`  
  用默认小模型回答一个简单问题，可直接运行：
  ```bash
  python3 ask_ollama.py
  ```
  脚本内可修改 `MODEL`（如 `qwen3:0.6b` / `qwen3:8b-q4_K_M` / `qwen3:32b`）和 `QUESTION` 做测试。

---

## 三、万能 Agent（容器内）

工作区内有一套可自我更新的 Agent：能执行任意任务（文件读写、运行命令等），并能**自我更新提示词与协作配置**（不更新模型）。

### 3.1 安装与运行

```bash
conda activate birthplace
pip install -r requirements-agent.txt   # 若未装过
python -m agent.run "你的问题或任务"
python -m agent.run --interactive       # 交互模式
```

### 3.2 配置与自我更新

- **配置**：工作区根目录下 `agent_config.json`（模型、base_url、collaboration_rules、layers 等）。
- **系统提示词**：`agent_system_prompt.txt`，Agent 可通过工具 **update_system_prompt** 自行修改。
- **协作方式**：可通过工具 **update_agent_config** 更新 `collaboration_rules`、`layers` 等，从而改变任务拆解与协作方式。

模型仍由外部 Ollama 提供，Agent 只更新“怎么用模型”的提示与配置，不更新模型本身。

### 3.3 工具一览

工具按文件拆分在 `agent/tools/` 下，支持在 `agent/tools/` 内新增 `custom_*.py` 并定义 `TOOLS = [...]` 实现自我扩展，无需改核心代码。

| 工具 | 说明 |
|------|------|
| read_file / write_file / list_dir | 工作区内文件读写与列目录 |
| run_cmd | 在工作区下执行 shell 命令（禁止 sudo/docker 等） |
| run_python_code | 在工作区内执行 Python 代码片段，写代码后应实际执行并以结果为准 |
| web_research | 联网调研（ddgs 搜索 + 抓取正文），查实时信息优先用此而非 run_cmd 抓网页 |
| update_system_prompt | 用新内容替换系统提示词（自我更新） |
| update_agent_config | 用 JSON 更新配置（协作规则等） |
| read_agent_state / update_agent_state | 读写目标/待办/需求与技能等状态（agent_state.json） |
| write_memory | 将记忆写入 memories/年/月/日/（含 type、摘要等 metadata） |
| search_memories | 按问题 RAG 检索记忆 |
| list_memories_by_date | 按日（YYYY-MM-DD）列出记忆 |

所有文件与命令均限制在工作区目录内。

### 3.4 调度器与保持活跃

任务由**调度器**统一排队、按序执行（子进程 per 任务），队列空时按间隔注入「目前没有用户任务，请自行决定做什么」的空闲任务。

```bash
conda activate birthplace
# 启动调度器（常驻）
python -m scheduler.run

# 手动入队一条用户任务（另一终端或先执行再启动调度器）
python -m scheduler.run --enqueue "你的任务"
# 或将任务追加到 scheduler/incoming.txt（一行一条）
```

调度器配置见工作区根目录 `scheduler_config.json`（空闲间隔、空闲提示词、incoming 文件路径）。

### 3.5 监控 API

容器内提供 HTTP API，供宿主机提交任务、查状态、查记忆（宿主机可据此做前端）。

```bash
conda activate birthplace
# 在工作区根目录启动 API（例如 0.0.0.0:8000）
uvicorn api:app --host 0.0.0.0 --port 8000
```

- **GET /ping** 最轻量健康检查（不依赖工作区、不 import agent）
- **GET /** 服务说明与端点列表
- **POST /task** 提交用户任务（body: `{"text": "任务内容"}`）
- **GET /status** 当前待处理任务数、incoming 文件路径、是否有记忆目录
- **GET /memories?date=YYYY-MM-DD** 按日列出记忆
- **GET /memories?q=查询** 按问题 RAG 检索记忆
- **GET /debug/llm** 最近一次运行的 LLM 输入/输出（供前端 debug 展示）

**宿主机前端**：工作区内目录 **`host_frontend_ext/`** 为独立前端（index.html + config.js + app.js），可**整体复制到宿主机**后修改 `config.js` 中的 `API_BASE`，用浏览器打开 index.html 即可提交任务、查状态、查记忆。详见 `host_frontend_ext/README.md`。API 故障排查见 **`API_自检.md`**。

---

## 四、开发约定

1. **写入范围**：仅在工作区目录内创建或修改文件，不要依赖或写入工作区外的持久化路径。
2. **依赖安装**：使用 conda 环境 **birthplace** 或工作区内 venv 安装依赖；Agent 见 `requirements-agent.txt`。
3. **推理**：保持通过 `http://host.docker.internal:11434` 调用 Ollama，无需在容器内再拉模型。

---

## 五、更多文档

- **开发时间线与踩坑**：`dev/developing_timeline.md`（联网调研、提示词重构、工具拆分、MetaGPT 对比、实验约定等）
- **设计元文档（供 Agent 与人类查阅）**：`META_README_for_agent.md`（项目目标、技术拍板、实现计划与阶段）
- **API 自检与故障排查**：`API_自检.md`（Ollama 不通、前端 Empty reply 等）
- **容器内任务同步记录**：`cursor_task_synchronization_in_containe.md`（从环境搭建到当前能力的对话导出）

---

## 六、常用自检命令（容器内）

```bash
# GPU
nvidia-smi

# Ollama 连通性
curl -s "http://host.docker.internal:11434/api/tags" | head

# 简单问答（不经过 Agent）
python3 ask_ollama.py

# Agent 单次任务（需先 conda activate birthplace）
python -m agent.run "列出当前目录"
```

---

本文档仅描述容器内可见的环境与约定，不涉及容器外宿主机路径或 Docker 构建细节。
