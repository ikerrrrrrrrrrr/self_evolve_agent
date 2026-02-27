# 开发时间线与踩坑记录

## 总体目标

在 **Docker 容器内** 跑一个「住在家里的」常驻 Agent：能执行任意任务、通过**好奇心驱动**主动查新与学习，并可在不换模型的前提下**自我更新**（改系统提示词与协作方式）。推理用宿主机 Ollama（如 qwen3:32b），宿主机以**浏览器**为唯一入口做任务下发、状态查看与记忆检索；Agent 有记忆（RAG + 按日 trace），空闲时自选做事（查新、反思、回顾记忆等），而非被动等指令。

### 意识形态对齐（来自 META_README）

- **终极目的**：完成用户任务。**自我更新是手段，不是目的**；一切自我更新（改提示词、改配置、加工具、查新、写反思）都是为了更好地完成用户任务与保持可用性。
- **角色比喻**：Agent 像住在容器里的「人」，把 Docker 当「家」来管理；工具与可更新的提示词/配置都是为完成任务服务，不喧宾夺主。
- **产品定位（用户拍板）**：**自主生命优先，完成任务为辅**。即：agent 的主基调是「像人一样持续思考、学习、自主运行」的自主生命体；完成用户任务是其重要能力之一，但不喧宾夺主；空闲时以内在动机（成长、好奇、秩序等）驱动行为，用户任务到来时则优先响应。

## 一、做过的事

### 1. 联网调研：用 DuckDuckGo / ddgs，不用 curl
- **实现**：`agent/web_research.py`（DuckDuckGo 搜索 → 抓前 N 条 URL 正文 → 拼接返回），`agent/tools.py` 增加 `web_research` 工具，系统提示里写明查实时信息优先用 web_research。
- **依赖**：从 `duckduckgo-search` 切到 `ddgs`（前者已更名），可选 `trafilatura` 做正文提取。
- **参考**：`ai_searcher_readme.md` 的思路（搜索 + 抓取正文）。

### 2. Agent 人设与空闲任务多样性
- **人设**：住家常驻助手、好奇心驱动、希望自己变好；善用 web_research / write_memory / 工具链。
- **空闲任务**：不再每次都只写「今日反思」，可 web_research 查新、search_memories 回顾、list_dir 看今天产生了什么；空闲提示里强调「优先用好奇心驱动」。

### 3. 搜索「有用」且「具体」
- **问题**：空闲时总查「2026年XX领域三大趋势」类大而空题目，结果像公关稿，没啥用。
- **做法**：系统提示 + 空闲提示里要求：优先查与「近期经历摘要」相关的小问题或新动态，查具体话题、可后续用上的内容，避免大而空的年度综述。

### 4. 自我更新动机（不写死）
- **目标**：让 agent 有「想变好」的动机，在学到与工作相关的东西时主动考虑记一笔或更新提示/配置，而不是硬编码「每日必须自我更新」。
- **做法**：在提示里写「你希望自己变好」「学到与你怎么工作有关时，可以主动选择记一笔或加一点要点；做不做、何时做由你判断，无强制」。

### 5. 演示运行必须真实执行、结尾不说「需要我…吗」
- **问题**：用户让「开发新工具并调用给我看」时，agent 只 write_file 写了代码，在回复里**虚构**了运行过程和输出，没有用 run_cmd 实际执行。
- **问题**：回复常以「需要我继续完善吗」「需要我进一步…吗」结尾。
- **做法**：系统提示里加「结果为准」「要演示运行时用 run_cmd 实际执行并展示真实输出」「说完即止，不主动问下一步」（后并入正向原则）。

### 6. 提示词重构：从「别这样」堆砌到「身份 + 正向原则」
- **问题**：每发现一个就加一条「别这样」，不优雅，且负向指令易激活被禁止概念、禁令多了会导致缩手缩脚降智。
- **做法**：查了业界做法后，重写 `agent_system_prompt.txt` 为「身份」块 +「工作方式」5 条正向原则（查实时用 web_research、搜索具体有用、学到可自更、结果为准、说完即止），把原先多条「别这样」收进原则，以后新问题优先改/细化某条原则而不是再加禁令。

### 7. 工具按文件拆分（便于自我更新）
- **目的**：若 agent 要自动更新自己（如新增/修改工具），每个 tool 一个文件更方便：agent 只需 `write_file` 新增或改一个文件，不必改一个大而全的 tools.py。
- **做法**：`agent/tools.py` 拆成包 `agent/tools/`：`common.py`（共享路径/常量）、`files.py`、`run_cmd.py`、`self_update.py`、`memory.py`、`web.py` 各导出 `TOOLS = [...]`；`__init__.py` 的 `get_tools()` 先收集内置模块，再**发现 `custom_*.py`** 并收集其 `TOOLS`。这样 agent 在 `agent/tools/` 下写 `custom_xxx.py` 并定义 `TOOLS = [my_tool]` 即可注册新工具，无需改核心代码。

### 8. 目前模型架构

工作区根（如 `/root/birthplace`）下主要结构：

```
agent/                 # 单 agent 主逻辑
├── config.py          # 工作区、agent_config.json、系统提示词读写
├── run.py             # 主循环：Ollama + 工具多轮调用，近期经历摘要注入，trace 写入 memories
├── memory_rag.py      # 记忆 RAG：Chroma + Ollama embedding，search_memories / list_memories_by_date
├── web_research.py    # 联网调研：ddgs 搜索 + 抓取 URL 正文
└── tools/             # 工具包（按文件拆分，支持 custom_*.py 扩展）
    ├── __init__.py    # get_tools()，内置 + 发现 custom_*.py
    ├── common.py      # 工作区路径、常量
    ├── files.py       # read_file, write_file, list_dir
    ├── run_cmd.py     # run_cmd
    ├── self_update.py # update_system_prompt, update_agent_config
    ├── memory.py      # write_memory, search_memories, list_memories_by_date
    └── web.py         # web_research（+ 可选 DuckDuckGo 备用）

scheduler/             # 任务调度
├── config.py          # 读取 scheduler_config.json
├── queue.py           # FIFO 队列，空闲间隔注入
└── run.py             # 轮询 incoming.txt，subprocess 跑 agent.run

api.py                 # FastAPI：/ping, /task, /status, /memories（工作区根下 uvicorn 启动）
memories/              # 记忆与 trace：按 年/月/日 存 *_task_trace.json、reflection 等
agent_config.json      # 模型、base_url、recent_memories_entries 等
agent_system_prompt.txt
scheduler_config.json
```

- 启动命令：

```bash
# 调度器常驻
python -m scheduler.run
# 手动入队一条用户任务（另一终端或先执行再启动调度器）
python -m scheduler.run --enqueue "你的任务"
# 或将任务追加到 scheduler/incoming.txt（一行一条）
```


---

## 二、踩到的坑

### 1. 显存拉满时没法「Router 小模型 + 主 agent 大模型」
- **想法**：形态 1 Router——Router 用小模型做意图+调工具，主 agent 用大模型收尾，提高鲁棒性。
- **坑**：单卡显存已被大模型占满，若 Router 用小模型就要「卸大装小、再装回大」，换载一次几十秒到一分钟，延迟不可接受。
- **结论**：在单卡满显存下，形态 1 双 LLM 不现实；若要做 Router，要么「规则 Router + 预执行」不占显存，要么等双卡/显存有余量再上小模型 Router。

### 2. 每发现一个问题就加一条「别这样」
- **坑**：提示里「不要虚构」「不要问下一步」「不要大而空搜索」等越堆越多，既不优雅，也容易让模型过度保守、缩手缩脚。
- **结论**：改为「身份 + 少量正向原则」，新问题尽量收进现有原则或改表述，不追加新禁令。

### 3. duckduckgo-search 已更名
- **坑**：`duckduckgo-search` 包会提示改名为 `ddgs`，且有时返回 0 条（限流/地区）。
- **做法**：依赖改为 `ddgs`，代码里 `from ddgs import DDGS`；保留 LangChain DuckDuckGo 作备用。

### 4. update_agent_config 参数格式
- **坑**：主 agent 多次把 `updates_json` 当 dict 传，导致工具报错、多轮无效调用。
- **可选修复**：在 tools 里对 `update_agent_config` 做兼容，若入参是 dict 则内部 `json.dumps` 再写配置（未在本次时间线内实现）。

---

## 三、遇到的问题（现象与对应处理）

| 现象 | 处理 |
|------|------|
| 「复数/复述一下提示词」被理解成「更新」提示词，误调 update_system_prompt / update_agent_config | 讨论过 Router 形态 1/2、规则 Router；当前靠提示原则「结果为准」+ 若做只读任务应 read_file；未上 Router |
| 结尾总问「需要我…吗」「要继续…吗」 | 收进正向原则「说完即止，不主动问下一步」 |
| 开发并调用新工具：只写文件，回复里虚构运行结果 | 原则「要演示运行用 run_cmd 实际执行并展示真实输出」 |
| 空闲时搜大而空题目，结果没啥用 | 原则「搜索要具体、有用，与近期经历相关」 |
| Agent 查了新知识（如 MCP+LangChain）从不尝试更新自己 | 人设 + 原则「学到与工作相关可记一笔或更新；做不做由你判断」 |
| 每次调用 agent 能看到啥记忆？ | 每次自动注入「近期经历摘要」（最近 N 条 task_trace 的一行摘要）；更早/细的记忆需主动调 search_memories / list_memories_by_date |

---

## 四、当前状态摘要

- **提示词**：`agent_system_prompt.txt` 为「身份 + 5 条工作方式（正向原则）」结构。
- **空闲任务**：`scheduler_config.json` 中 idle_prompt 要求查具体问题或与近期经历相关的小话题，避免年度趋势大题目。
- **工具**：web_research（ddgs）、write_file、read_file、list_dir、run_cmd、update_system_prompt、update_agent_config、write_memory、search_memories、list_memories_by_date 等。
- **未做**：Router（规则版或双 LLM 版）、update_agent_config 的 dict 入参兼容。

---

## 五、从 MetaGPT 学到的（与我们的不足）

参考仓库：`MetaGPT-main`（软开公司多智能体工作流）。下面是对其设计的梳理，以及和我们当前 agent 的对比与可借鉴点。

### 5.1 MetaGPT 的设计要点

**1. 协作与数据传递：Message 是唯一载体**

- 智能体之间**只通过 Message 传递数据**，不直接调用彼此。Message 带 `content`、`cause_by`（由哪个 Action 产生）、`sent_from`（谁发的）、`send_to`（发给谁，默认 MESSAGE_ROUTE_TO_ALL）。
- **路由**：Environment 的 `publish_message(msg)` 根据 `msg.send_to` 和每个 Role 的 `addresses` 判断投递到谁；Role 的 `_observe()` 从自己的 `msg_buffer` 里取「我订阅的」消息（`cause_by in watch` 或 `name in send_to`），只处理自己关心的。
- **下游显式指定**：例如 WritePRD 产出后可以设 `send_to="Alex"`（Architect 名字），形成 PRD → Architect → Design → Engineer 的流水线；而不是「大家抢同一条消息」。

**2. 引导调用工具：Role + Action + 多种 react 模式**

- **Role** = profile + goal + constraints + **一列 Action**；每个 Action 有 name、可接 LLM、可产出结构化 `instruct_content`（给下游 Action 用）。
- **三种 react 模式**：
  - **react**：每轮 _think（LLM 选下一步 state/action）→ _act（执行当前 Action）→ 循环，直到 _think 返回 -1。
  - **by_order**：按 actions 顺序依次执行（如 PM：PrepareDocuments → WritePRD），不做 LLM 选 action，适合固定 SOP。
  - **plan_and_act**：先规划一列 Task，再逐条 _act_on_task，适合多步任务。
- 工具调用被**封装在 Action 里**（如 WritePRD、RunCode、ExecuteNbCode），Role 不直接「有一堆 tool 给 LLM 选」，而是「选哪个 Action → 该 Action 内部再调 LLM/工具」；这样**先选步骤、再执行**，步骤边界清晰。

**3. 结构化输出与下游消费**

- Action 可返回 `ActionOutput(content=..., instruct_content=...)`；`instruct_content` 是 Pydantic 模型（如 WritePRDOutput、WriteDesignOutput），下游 Action 用 `with_messages[-1].instruct_content` 拿结构化输入，减少「上一环自然语言、下一环再解析」的不稳定。

**4. 兜底与异常**

- **统一异常**：`handle_exception` 装饰器（可指定 exception_type、default_return），失败时打日志、返回默认值，不直接崩。
- **重试**：Data Interpreter 里 `_write_and_exec_code` 有 `max_retry=3` 的写代码→执行循环；Git 操作用 tenacity 的 `@retry`。
- **恢复**：Team 支持从序列化点 `deserialize(stg_path)` 恢复；Role 有 `recovered`、`latest_observed_msg`，可从断点继续。

**5. 成本与轮次控制**

- `Context` 里有 `cost_manager`，Team `invest(investment)` 设预算，每轮 `_check_balance()`，超预算抛 `NoMoneyException` 停跑。
- `n_round` 限制仿真轮数；Environment `is_idle` 为真（所有 Role 的 msg_buffer 空且无 todo）时提前结束。

---

### 5.2 我们当前做得不好的地方（对比 MetaGPT）

| 维度 | MetaGPT | 我们（birthplace） |
|------|---------|-------------------|
| **协作/数据传递** | 多 Role，Message 带 cause_by/send_to，环境统一路由；下游谁消费由消息显式指定 | 单 agent，没有「消息路由」「发给谁」；没有多智能体，也就没有「谁订阅哪类消息」 |
| **引导调用工具** | Action 序列 + react 模式（by_order / react / plan_and_act），先选步骤再执行；工具在 Action 内 | 单 agent 一次拿到全部 tools，完全靠 LLM 选 tool；没有「步骤/阶段」概念，容易误选（如该 read_file 却调 update_*） |
| **结构化输出** | ActionOutput + instruct_content，下游直接拿 Pydantic 模型 | 工具返回多为字符串，没有「上一环结构化、下一环消费」的契约 |
| **兜底** | handle_exception、max_retry、序列化恢复 | 工具失败就返回错误字符串，没有统一重试/降级；没有断点恢复 |
| **成本/轮次** | 预算、n_round、is_idle 提前停 | 只有 max_tool_rounds，没有预算、没有「空闲即停」的明确语义 |

**概括**：我们是「单 agent + 一大把 tools + 长提示词」，行为靠 LLM 自觉；MetaGPT 是「多 Role + 明确 SOP（Action 顺序或 plan）+ Message 路由 + 结构化上下游」，协作和工具调用被**流程和数据结构**约束住了一大部分。

---

### 5.3 可借鉴的点（在不重写的前提下）

1. **Message 化与「近期经历」**  
   我们的「近期经历摘要」已经是「把历史压成一段给 agent 看」；可以再进一步：把每次工具结果也当成「内部 Message」，带 cause_by（哪个工具）、sent_from（自己），这样后续若引入第二层（如规则 Router 或轻量第二 agent），可以有统一的消息格式和路由语义。

2. **工具分组 / 步骤化**  
   不一定要上多 Role，但可以**在提示里或工具描述里**区分「只读类」「写配置类」「执行类」，或约定「涉及提示词/配置的修改，必须先 read_file 再决定是否 update」；相当于用提示 + 工具命名/描述做「软 SOP」，减少误用。

3. **结构化工具输出**  
   对关键工具（如 search_memories、web_research）定义「建议下游用法」：例如返回时带固定字段（title、url、summary），或约定「若需写记忆，请用 write_memory 的 content 字段填如下结构…」，便于后续若加第二 agent 或自动化流水线时直接消费。

4. **兜底**  
   对易失败的工具（如 web_research、run_cmd）加**有限次重试**或 `handle_exception` 式装饰器，失败时返回简短错误信息而非抛异常，避免一整轮 trace 废掉。

5. **成本/轮次**  
   若有长时间无人值守需求，可加「单次任务最大 token 或最大工具轮数」的硬上限，并在 scheduler 侧记录「本轮是否超时/超轮」，便于后续做空闲策略或告警。

---

## 六、外部 guidance 建议与讨论

来源：`dev/ideas/guidance1.txt`、`guidance2.txt`，以及附录参考（Agent0、ACE、MDPI、Misevolution、ATP），摘要见 `dev/ideas/附录_参考摘要.md`。

### 6.1 建议归纳（来自 guidance）

- **持续循环 + 醒/睡**：外部守护循环「加载状态 → 调用 LLM → 解析并执行工具 → 写记忆 → 判断是否休眠」；LLM 输出带 **next_wake（分钟数）**，守护进程据此 sleep 再唤醒；单次任务内「持续 react 直到 agent 认为没事做」，再由 agent 决定下次多少分钟后唤醒（目前 idle_interval 为配置写死）。
- **动机系统**：不能只靠「你有好奇心」；可引入内在需求（成长/能力/好奇/秩序）数值 + 自然衰减、目标与待办列表、能力/技能清单 + 「略高于当前水平」的挑战；需求/技能由外部根据实际执行结果做客观更新，避免模型自说自话。
- **工具与 run_code**：在允许「后果自负」的前提下给足能力（run_command、pip/apt、run_python_code 等）；**run_code/自我验证**——写代码后必须执行并看结果，成长与「真的做到了」挂钩，避免「又聪明又傻」（能写 MNIST 却只搜索）。
- **消息化 + 工具分组**：工具结果带 cause_by/sent_from 等，为多 agent 或复杂调度留接口；工具分组（只读/执行/写配置）并在提示里约束「改配置前先 read_file」。
- **错误与兜底**：易失败工具加重试或 handle_exception；单次任务最大轮数/token 上限。

### 6.2 与 META_README 的张力与拍板

- **张力**：META_README 强调「终极目的是完成用户任务，自我更新是手段」；guidance 目标是「像人一样持续思考、自主运行」的 AI 人，完成用户任务为其中之一。
- **用户拍板**：**自主生命优先，完成任务为辅**。即主基调是自主生命体，用户任务为辅；与上文「产品定位」一致。

### 6.3 附录参考摘要（与 guidance 的对应）

| 参考 | 要点摘要 |
|------|----------|
| **Agent0** | 零数据自进化；Curriculum Agent + Executor 共进化、工具集成推理；可借鉴任务难度与工具使用设计。 |
| **ACE** | 执行反馈 → Reflector 分析 → Skillbook 更新 → 注入 Agent；与「反思 + 更新策略/提示」一致，可轻量化落地。 |
| **MDPI (Future Internet 17, 404)** | Agentic AI 定义、框架（MetaGPT/LangChain 等）、规划/记忆/反思/目标架构、评估与挑战综述；全文见 `dev/ideas/mdpi`。 |
| **Misevolution** | 自进化误进化风险（记忆/工具/工作流）；可作为风险清单与设计约束。 |
| **ATP (arXiv:2510.04860)** | 自进化导致对齐 tipping；长期运行需预期行为漂移，宜观察与记录。 |

### 6.4 待落地方向（讨论后可选）

- 单次任务内「持续 react 直到 agent 认为没事做」+ 解析 **next_wake**，调度器据此 sleep 再发起新调用。
- 轻量「状态文件」（目标/待办/简单需求或技能），每轮前后读写并注入提示。
- **run_python_code**（或基于 run_cmd 封装），并在提示里要求「写代码就要跑、以运行结果为准」。
- 工具分组与消息化（提示内区分只读/执行/写配置；工具返回带结构化字段）。
- 「失控」边界写成简短实验约定（资源上限、不挂载磁盘等），便于回溯设计意图。

---

## 七、实验约定与失控边界

为长期运行与回溯设计意图，将「失控」边界与资源约束写成简短约定（与 Misevolution/ATP 风险意识一致）：

- **资源上限**：单次任务有最大工具轮数（`max_tool_rounds`）与可选单次最长时间（`max_task_seconds`）；调度器对单次子进程设超时（如 3600s）。超轮/超时后优雅结束并写入 trace 与 `stopped_reason`。
- **执行边界**：Agent 仅在工作区内读写与执行；禁止 sudo/docker/ssh/破坏性系统命令（见 `agent/tools/common.py`）；run_cmd/run_python_code 在工作区或临时目录内执行，不挂载宿主机敏感路径。
- **后果自负**：自我更新（改提示词、配置、状态、工具）与 run_code/run_cmd 由 agent 自主决定，结果由运行环境承担；建议在 Docker 内运行、不挂载宿主机磁盘，以便隔离与回溯。
- **观测**：调度器记录并打印「本轮超时/超轮」；trace 与 agent_last_result.json 供事后分析行为漂移与设计回溯。
