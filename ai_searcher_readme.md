# 本地网页调研 Agent 示例

用 **Ollama（本地模型）+ DuckDuckGo（免费搜索）+ URL 抓取** 实现类似 Cursor Agent 的「先检索、再调研网页」能力，全部可本地运行。

## 能力

- **搜索**：DuckDuckGo，无需 API Key
- **抓取**：对任意 URL 发 GET，把页面内容交给模型
- **推理**：本地 Ollama（如 qwen3:32b / qwen3:8b）

Agent 会自己决定：先搜什么 → 要不要点进某个链接 → 抓取后总结回答。

## 环境

- Python 3.10+
- 已安装并运行 [Ollama](https://ollama.com)，且拉过至少一个模型（如 `ollama pull qwen3:8b`）

## 安装与运行

```bash
cd learning_agents
pip install -r requirements.txt
```

修改 `web_research_agent.py` 里的 `OLLAMA_MODEL` 为你的模型名（如 `qwen3:8b`、`llama3.2`、`mistral`），然后：

```bash
python web_research_agent.py
```

会跑一个示例问题（LangChain 与 LangGraph 区别），并打印 Agent 的最终回答。

### AI 搜索器（推荐，生产向）

`ai_searcher.py`：搜索词拆解 → 多词搜索 → 并行抓取（重试 + 正文提取）→ 相关度排序 + 内容预算取用 → 汇总（带 [1][2] 引用）。

- **配置**：`config.py` 统一管理参数；环境变量 `AI_SEARCHER_MODEL`、`AI_SEARCHER_CONTENT_BUDGET`、`AI_SEARCHER_MAX_PAGES` 等可覆盖。
- **正文提取**：优先用 `trafilatura` 抽主文（去广告/导航），失败则正则去 HTML。
- **抓取**：请求失败时指数退避重试，减少偶发网络/429 导致整批失败。

```bash
# 交互模式
python ai_searcher.py

# 直接传入问题
python ai_searcher.py "你的问题"

# 显示中间步骤
python ai_searcher.py -v "你的问题"

# 只输出总答案+参考链接（便于重定向到文件，无中间步骤/TLS 噪音）
python ai_searcher.py -q "你的问题" > outs.txt
```

---

## AI 搜索器（ai_searcher.py）技术规格（Clean-Room 复现用）

以下内容足够让另一个实现者在不看源码的情况下，仅凭本 README 复现 `ai_searcher.py` 的满血逻辑与行为。

### 1. 总体流程（单次 run_search）

```
用户问题 (str)
    → [Step 0] search_agent: LLM 拆解为多条搜索词 (list[str])
    → [Step 1] 对每条搜索词调用搜索引擎，按 href 去重合并，得到 search_results
    → [Step 2] 对合并后的 URL 列表并行抓取；对每个 URL 的 raw HTML 做正文提取 → pages (list[dict])
    → [Step 3] filter_agent: LLM 对 pages 按相关度排序得到序号列表；select_by_budget 按预算取用子集 → selected (list[dict])
    → [Step 4] summary_agent: 仅用 selected 的正文汇总，要求 [1][2] 引用与来源顺序一致
    → 返回 (answer: str, ref_links: list[{"title", "url"})
```

- 若 Step 1 后无任何 URL：直接返回 `("未找到任何链接，请换一个问法或稍后重试。", [])`。
- 所有「页面」相关结构见下文数据结构说明。

### 2. 数据结构（约定）

- **单次搜索引擎返回的一条结果**：`{"title": str, "href": str, "body": str}`。其中 `body` 即摘要/snippet，与 `href` 一一对应。
- **合并后的 search_results**：`list` 上述 dict，按 **href 去重、先出现先保留**（即用 `seen.add(href)` 控制）。
- **抓取并提取后的单页 page**：  
  `{"url": str, "title": str, "snippet": str, "preview": str, "content": str, "main_text": str}`  
  - `url`: 同 href  
  - `title` / `snippet`: 来自该 url 在 search_results 中的 meta（title, body）  
  - `preview`: `main_text[: config.preview_chars]`（用于给 filter_agent 看）  
  - `content`: 原始 HTML 或 `"[抓取失败: ...]"` 字符串  
  - `main_text`: 从 content 提取的正文；抓取失败时可为 `"[抓取失败: ...]"` 或空
- **ref_links 中每条**：`{"title": str, "url": str}`。title 若为空则用 url。

### 3. 配置（SearcherConfig）完整定义

所有参数来自 `config.py`；环境变量仅在注明时覆盖，否则用默认值。

| 字段 | 类型 | 默认值 | 环境变量 | 说明 |
|------|------|--------|----------|------|
| ollama_model | str | "qwen3:32b" | AI_SEARCHER_MODEL | Ollama 模型名 |
| temperature | float | 0.2 | — | LLM 温度 |
| num_predict | int | 2048 | — | 最大生成 token 数 |
| max_search_queries | int | 10 | AI_SEARCHER_MAX_QUERIES | 搜索词拆解条数上限 |
| results_per_query | int | 12 | AI_SEARCHER_RESULTS_PER_QUERY | 每条搜索词拉取的结果数 |
| max_parallel_fetch | int | 30 | AI_SEARCHER_MAX_FETCH | 最多抓取多少个 URL（只取合并去重后的前 N 个） |
| fetch_timeout | int | 15 | AI_SEARCHER_FETCH_TIMEOUT | 单次 HTTP 请求超时（秒） |
| fetch_retries | int | 2 | — | 失败后重试次数（总尝试 = fetch_retries + 1） |
| fetch_retry_delay | float | 1.0 | — | 首次重试前等待秒数，之后每次翻倍（指数退避） |
| use_trafilatura | bool | True | — | 是否优先用 trafilatura 提取正文 |
| preview_chars | int | 500 | — | 给 filter_agent 的每页正文预览长度（字符） |
| filter_content_budget | int | 28000 | AI_SEARCHER_CONTENT_BUDGET | 选中页总正文字符数预算（用于 select_by_budget） |
| max_pages_for_summary | int | 12 | AI_SEARCHER_MAX_PAGES | 最多取多少页参与汇总（同时是 select_by_budget 的页数上限） |
| max_content_per_page | int | 6000 | — | 单页送入汇总或计预算时的截断长度（字符） |
| fetch_max_workers | int | 8 | — | 并行抓取线程数 |

环境变量解析约定：整型用 `str.strip().isdigit()` 判断后再 `int(v)`；字符串用 `v.strip() if v else default`。

### 4. 搜索引擎与抓取

- **搜索**：使用库 `ddgs`，调用 `DDGS().text(query, max_results=config.results_per_query)`。返回列表每项为 dict，需取 `title`、`href`、`body` 组成 `{"title","href","body"}`。异常时返回 `[]`。
- **抓取**：对每个 URL 使用 `requests.get(url, timeout=config.fetch_timeout, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; rv:109.0) Gecko/20100101 Firefox/115.0"})`。仅当 `url.startswith("http")` 且非空才请求；否则返回 `(url, "")`。失败时返回 `(url, "[抓取失败: {last_err}]")`。重试逻辑：共 `fetch_retries + 1` 次尝试，每次失败后 `time.sleep(delay)` 再 `delay *= 2`。
- **并行**：`ThreadPoolExecutor(max_workers=config.fetch_max_workers)`，对 `urls[: config.max_parallel_fetch]` 中每个 URL 提交 `fetch_one`，用 `as_completed` 收集结果，顺序不要求与 urls 一致，但需保留全部 `(url, raw)` 用于后续与 search_results 按 href 对齐。

### 5. 正文提取（extract_main_text）

- 输入：`url`、`raw_html`、`config`。
- 若 `raw_html` 为空或以 `"[抓取失败"` 开头：直接返回 `raw_html` 或 `""`。
- 若 `config.use_trafilatura` 为 True 且已安装 trafilatura：  
  - 调用 `trafilatura.extract(raw_html, url=url, include_comments=False, include_tables=True)`。  
  - 若结果非空且 `len(result.strip()) > 100`，返回 `result.strip()`；否则走 fallback。  
  - 若抛出异常，也走 fallback。
- Fallback（无 trafilatura 或上述未返回有效正文）：  
  - 用正则去掉 `<script...>...</script>`、`<style...>...</style>`（忽略大小写）。  
  - 再用正则把任意 `<...>` 替换为空格，然后把连续空白压成单空格，strip。  
  - 可选 `max_len` 截断（本项目中 fallback 不传 max_len，即不截断）。

### 6. 三个 Agent 的提示词与解析

#### 6.1 search_agent

- **系统提示（一字不差）**：  
  "你是搜索词拆解助手。用户会输入一个搜索问题。"  
  "请将其拆解为 1～N 条「适合直接丢给搜索引擎」的搜索词或短句。"  
  "规则：简单问题可只保留原句或 1～2 个变体；复杂问题按不同角度、关键词拆成多条。"  
  "务必保留用户问题的核心意图（例如「怎么/如何做」「具体步骤」「设计方法」），使搜索词能直接支撑回答该问题，而不是只搜到泛泛的背景介绍。"  
  "务必把用户原句也放进列表里（可放最后）。多多益善，但不要重复语义。"  
  "只输出一个 JSON 数组，例如 [\"词1\", \"词2\", \"用户原句\"]。不要解释。"
- **用户消息**：`"用户问题：{user_question}"`
- **解析**：从 LLM 回复中找第一个 `[...]`（正则 `r"\[[\s\S]*?\]"`），将其中 `"` / `'` 等统一为双引号后 `json.loads`。若得到 list 且非空：  
  - 转为 `[str(x).strip() for x in arr if x and str(x).strip()]`，再截断到 `config.max_search_queries` 条。  
  - 若用户原句 `user_question.strip()` 不在列表中，则 append。  
  - 用 `list(dict.fromkeys(...))` 去重并保序，返回。  
- **解析失败或非 list**：返回 `[user_question.strip()]`。

#### 6.2 filter_agent

- **系统提示（一字不差）**：  
  "你是筛选助手。用户有一个问题，并已并行抓取多篇网页。"  
  "请按「与问题的相关度」从高到低，对所有候选进行排序。"  
  "输出一个 JSON 数组：按相关度排列的序号，最相关的在前，例如 [3, 0, 5, 1, 2, 4]。"  
  "可以包含全部候选，也可以只包含你认为相关的部分；尽量把有价值的都排进去。不要解释。"
- **用户消息**：`"用户问题：{query}\n\n候选网页：\n{block}"`，其中 block 为每页一行：  
  `"[{i}] {title}\n    URL: {url}\n    摘要: {snippet}\n    预览: {preview}..."`，preview 为 `(p.get("preview") or "")[: config.preview_chars]`，页与页之间 `"\n\n"` 连接。
- **解析**：先找 `\[[\s\d,]+\]` 解析为 JSON 整数数组；若均为 int 且落在 `[0, len(pages))`，返回过滤后的序号列表。若失败，再尝试匹配 `[\d\s,]+`，按逗号拆分，取可转为整数的部分，同样做 0～len(pages)-1 过滤；若得到非空列表则返回。否则返回 `list(range(min(config.max_pages_for_summary, len(pages))))`。

#### 6.3 summary_agent

- **系统提示（一字不差）**：  
  "你是汇总助手。根据下面若干网页的正文，针对用户问题写一份简洁、准确的总结（建议 1～2 段，必要时列要点）。"  
  "重要：若用户问的是「怎么/如何」做某事（步骤、方法、设计、操作），回答必须以步骤、要点或操作指南为主，直接回应「怎么做」，不要写成泛泛的行业综述或背景介绍。"  
  "若用户问的是概念、对比或概况，再写概括性总结。"  
  "若某句结论来自某篇来源，请在句末用 [1][2] 等形式标注，数字对应下方「来源」顺序。不要编造来源编号。"
- **用户消息**：`"用户问题：{query}\n\n网页正文（来源编号与参考链接顺序一致）：\n{block}"`，其中 block 为每页一段：`"[来源 {idx}] {title}\nURL: {url}\n\n{text}"`，正文 `text` 为 `extract_fn(p)`，若超过 `config.max_content_per_page` 则截断并加 `"..."`；段与段之间 `"\n\n---\n\n"` 连接。
- **返回**：LLM 回复的 `(msg.content or "").strip()` 即最终答案。

### 7. select_by_budget 逻辑

- 输入：`pages`、`ordered_indices`（filter_agent 返回的序号列表）、`config`、`extract_fn(p)` 返回该页用于计数的正文。
- 按 `ordered_indices` 顺序遍历，维护 `used`（已用字符数）和 `selected`（已选中的 page dict）：
  - 若 `len(selected) >= config.max_pages_for_summary`：停止。
  - 若序号越界（<0 或 >= len(pages)）：跳过。
  - 当前页正文长度按 `size = min(len(text), config.max_content_per_page)` 计入；
  - 若 `used + size > config.filter_content_budget` 且 **selected 非空**：停止（不再加入当前页）；
  - 否则将当前页加入 selected，`used += size`。
- 返回 `selected`（保持 ordered_indices 中的顺序）。

### 8. LLM 调用方式

- 使用 `langchain_ollama.ChatOllama`，构造时传入 `model=config.ollama_model`、`temperature=config.temperature`、`num_predict=config.num_predict`。
- 每次调用：`llm.invoke([SystemMessage(content=...), HumanMessage(content=...)])`，取返回的 `msg.content`。

### 9. 主流程中的 _text_for_page 与 ref_links

- `_text_for_page(p)`：`p.get("main_text") or _strip_html_fallback(p.get("content") or "", None)`，即优先用已提取的 main_text，否则对 content 做一遍 fallback 去标签（同上，不传 max_len）。
- `ref_links`：从 `selected` 构造，每项 `{"title": (p.get("title") or "").strip() or p.get("url", ""), "url": p.get("url", "")}`。

### 10. 命令行与输出格式

- **参数**：`query` 位置参数（可选）；`-v`/`--verbose` 显示中间步骤；`-q`/`--quiet` 仅输出总答案与参考链接。无 query 时进入交互模式，提示 `"搜索 > "`，空行或 EOF/Ctrl+C 退出。
- **重定向友好**：当 stdout 非 TTY 时，执行 `sys.stdout.reconfigure(encoding="utf-8", errors="replace")`（stderr 同理），避免 Windows 下重定向到文件时 GBK 导致 UnicodeEncodeError。
- **日志**：verbose 时 `logging.basicConfig(level=logging.DEBUG, format="%(message)s")`，并把 `httpx`、`httpcore`、`urllib3`、`trafilatura` 及其子模块、`curl_cffi` 设为 WARNING，减少第三方库刷屏。
- **print_result 输出格式**：  
  - 分隔线：`SEP = "\n" + "=" * 60 + "\n"`  
  - 先打印 `SEP`、`"1. 总的答案"`、`SEP`、`answer`、空行  
  - 再打印 `SEP`、`"2. 参考链接（有代表性的原始链接，供你进一步阅读）"`、`SEP`  
  - 对 ref_links 每项：`"  [{i}] {title}"`、`"      {url}"`；若无则打印 `"  （无）"`，最后再一空行。

### 11. 依赖（ai_searcher 核心）

| 包 | 用途 |
|----|------|
| requests | HTTP 抓取 URL |
| ddgs (==9.10.0) | DuckDuckGo 搜索 `DDGS().text(...)` |
| langchain-ollama | ChatOllama |
| langchain-core | SystemMessage, HumanMessage |
| trafilatura (>=2.0) | 正文提取（可选，未安装则仅用正则 fallback） |

标准库：argparse, json, logging, re, sys, time, concurrent.futures (ThreadPoolExecutor, as_completed)。

### 12. 文件与入口

- 配置：单独模块 `config.py`，提供 `SearcherConfig` 与 `DEFAULT_CONFIG`（单例）。ai_searcher 内通过 `from config import DEFAULT_CONFIG, SearcherConfig` 使用。
- 入口：`python ai_searcher.py [query] [-v] [-q]`；`run_search(query, llm, config=None, verbose=False)` 返回 `(answer: str, ref_links: list[dict])`，便于被其他脚本调用。

---

## 依赖说明

| 包 | 作用 |
|----|------|
| langchain / langchain-community / langchain-core | 工具与消息抽象 |
| langchain-ollama | 对接本地 Ollama |
| langgraph | ReAct Agent（多轮搜索+抓取），可选 |
| duckduckgo-search | DuckDuckGo 搜索（web_research_agent 等） |
| ddgs | DuckDuckGo 搜索（ai_searcher 使用） |
| requests | URL 抓取 |
| trafilatura | 正文提取（ai_searcher，可选） |

若未安装 `langgraph`，脚本会退化为「单次搜索 + 一次总结」，不进行多轮 tool 调用。

## 模型要求

使用 LangGraph ReAct Agent 时，模型需支持 **tool calling**（如 qwen3、llama3.2、mistral 等较新模型）。若不支持，可改用「单次搜索 + 总结」模式（不依赖 langgraph）。ai_searcher 不依赖 tool calling，仅需模型能按提示输出 JSON 或文本。

## 自定义

- 在 `web_research_agent.py` 里改 `query` 或把 `main()` 包成函数，接收用户输入。
- 想换搜索源：可把 `DuckDuckGoSearchResults` 换成其他 LangChain 支持的搜索 tool（如 Tavily、Searxng）；ai_searcher 中可替换 `ddgs.DDGS().text()` 为其他搜索 API，保持返回 `[{"title","href","body"}]` 形状即可。
- 想换抓取方式：可换用 `UnstructuredURLLoader` 等，对复杂页面解析更好；ai_searcher 中只需保持 `fetch_one` 返回 `(url, raw_string)` 且失败时用 `"[抓取失败: ...]"` 等约定即可。
