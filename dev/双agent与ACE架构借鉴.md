# 双 Agent 与 ACE 架构借鉴（基于 reference_works 代码阅读）

基于 `reference_works/Agent0` 与 `reference_works/ace_framework-0.8.3` 的实际代码整理，用于指导 birthplace 的**架构**改动（而非提示词堆砌）。

---

## 一、Agent0 在代码里到底做了什么

### 1.1 双 agent 是「训练阶段」的双模型，不是推理时两个聊天角色

- **Curriculum Agent**：一个**单独训练的模型**，负责生成题目。  
  - 代码位置：`curriculum_train/question_generate/question_generate.py`  
  - 用固定 system prompt（「你是竞赛数学出题专家」），输出 `<question>...</question>` 和 `\boxed{answer}`。  
  - 训练用 `curriculum_train/` 下的 verl（RL 等），产出「出题模型」。

- **Executor Agent**：另一个**单独训练的模型**，负责解题并用工具（代码沙箱）。  
  - 代码位置：`executor_train/`（VeRL-Tool），多轮 tool calling + PPO/ADPO 训练。  
  - 数据来源：Curriculum 生成题目 → Executor 用当前模型解题 → 按自洽分数过滤（如 0.3–0.8）→ 作为训练数据训练 Executor。

- **共进化**：交替进行「训练 Curriculum → 生成题 → Executor 解题并过滤 → 训练 Executor」，两个模型在**训练阶段**互相驱动变强。  
  - 推理/部署时可以是：一个模型出题，一个模型解题；或只部署 Executor 做推理。

结论：Agent0 的「双 agent」是**训练架构**（两个模型 + 数据闭环），依赖 RL/微调。我们**不微调**时，不能照搬训练流程，但可以借鉴其**角色分工**在推理时用「双角色」实现。

---

### 1.2 推理阶段可借鉴：Curriculum 式「出题」+ Executor 式「执行」

在不训练的前提下，把「谁决定做什么 / 谁动手做」拆开：

- **角色 A（任务提出者，Curriculum 式）**：根据当前状态、近期经历、目标与待办，**只做一件事**——输出「下一步唯一要做的任务」的简短描述（一句话或几句）。不调用工具。
- **角色 B（执行者，Executor 式）**：输入 = 角色 A 的这条任务 + 可用工具。只负责把该任务用工具做完，输出结果和可选的 `IDLE: next_wake_minutes=N`。

这样就是**架构上的双阶段**：  
先「任务提出」再「任务执行」，同一套 LLM 用两种 prompt 顺序调用即可，无需两个模型、也无需训练。

---

## 二、ACE 在代码里到底做了什么

### 2.1 三角色：Agent、Reflector、SkillManager

- **Agent**（`ace/roles.py` 的 `Agent`）：  
  - 输入：`question`、`context`、**Skillbook（策略集合）**、可选的 `reflection`（上次反思）。  
  - 用 `skillbook.as_prompt()` 把策略注入 prompt，再调用 LLM，返回 `AgentOutput`（含 reasoning、final_answer、引用的 skill_ids）。

- **Reflector**（`ace/roles.py` 的 `Reflector`）：  
  - 输入：`question`、`agent_output`、`skillbook`、`feedback`（环境反馈）、`traces`（完整执行 trace）。  
  - 可选：RecursiveReflector 在沙箱里跑 Python 对 trace 做程序化分析。  
  - 输出：`ReflectorOutput`（含 error_identification、skill_tags、以及给 SkillManager 的 **UpdateBatch** 建议：ADD/UPDATE/DELETE 策略）。

- **SkillManager**（`ace/roles.py` 的 `SkillManager`）：  
  - 输入：`reflection`、当前 `skillbook`、进度等。  
  - 输出：`SkillManagerOutput`，其中 `update: UpdateBatch` 是若干 `UpdateOperation`（对 Skill 的增删改）。  
  - 然后 `skillbook.apply_update(update)` 持久化。

### 2.2 单轮流程（`ace/adaptation.py` 的 `_process_sample`）

1. `agent_output = agent.generate(question, context, skillbook, reflection)`  
2. `env_result = environment.evaluate(sample, agent_output)`（环境给 feedback）  
3. `traces = _build_traces(sample, agent_output, env_result)`  
4. `reflection = reflector.reflect(question, agent_output, skillbook, feedback, traces=traces)`  
5. `skill_manager_output = skill_manager.update_skills(reflection, skillbook, ...)`  
6. `skillbook.apply_update(skill_manager_output.update)`

下一轮 Agent 会带上更新后的 Skillbook，形成「执行 → 反思 → 更新策略 → 再执行」的闭环。**全部在推理时完成，无训练。**

---

## 三、对 birthplace 的架构建议（不动训练，只改推理架构）

### 3.1 从 Agent0 借鉴：推理时「双阶段」任务提出 + 执行

- **阶段 1（任务提出）**  
  - 仅在「空闲」时启用（无用户任务时）。  
  - 输入：近期经历、当前状态（目标/待办/需求）、可选上轮反思摘要。  
  - 输出：**一条**「本轮唯一要做的任务」描述（纯文本），例如：「用 run_python_code 写一个 MNIST 数据加载并打印 shape」。  
  - 实现：一次 LLM 调用，system 约束「你只输出一条任务描述，不要调用工具」，无需绑定 tools。

- **阶段 2（执行）**  
  - 输入：阶段 1 的这条任务（或用户任务） + 完整工具列表 + 状态/经历。  
  - 即现有 `run_agent` 的「执行」逻辑：多轮 react + 工具调用，直到结束或 IDLE。

这样**架构上**就与 Agent0 的「Curriculum 出题 / Executor 解题」对应，但用「同一模型、两段 prompt」实现，不涉及训练。

### 3.2 从 ACE 借鉴：Reflector + Skillbook 闭环

- **Skillbook**  
  - 存成一份「策略列表」（如 markdown 或 JSON），每条：内容 + 简要理由（从哪次失败/成功得来）。  
  - 每次执行前：把 Skillbook 内容注入 system 或单独一条 message（与 ACE 的 `skillbook.as_prompt()` 一致）。

- **Reflector（轻量）**  
  - 在现有 `reflect_after_trace(trace, final_answer)` 里实现。  
  - 输入：本轮 trace（含工具调用与结果）、final_answer、可选简单「环境反馈」（如：是否包含错误、是否跑通 run_python_code）。  
  - 输出：1–3 条「策略」或「教训」（字符串），格式固定，例如：「成功：当需要验证代码时，应使用 run_python_code 并检查退出码。」  
  - 实现：一次 LLM 调用，或先用规则从 trace 里检测 run_python_code 成功/失败再让 LLM 总结。

- **SkillManager（轻量）**  
  - 将 Reflector 输出的几条策略 append 到 Skillbook 文件（或去重后写入）。  
  - 可选：限制条数或按时间窗口只保留最近 N 条，避免无限膨胀。

这样**架构上**就与 ACE 的「执行 → Reflector 分析 trace → SkillManager 更新 Skillbook → 下次注入」一致，无需引入 ACE 的完整依赖。

---

## 四、落地顺序建议

1. **先做双阶段（Agent0 式）**  
   - 空闲分支：先调一次「任务提出」LLM → 得到一条任务文本 → 再调现有 `run_agent` 把该文本当 user_input 执行。  
   - 用户任务分支：不变，仍直接把用户输入当任务交给执行阶段。  
   - 这样先确立「任务提出 vs 执行」的架构分界，再逐步加约束或启发（如「任务要可验证、略高于当前能力」）。

2. **再做 Reflector + Skillbook（ACE 式）**  
   - 实现 `reflect_after_trace`：根据 trace 生成 1–3 条策略/教训。  
   - 持久化到 `skillbook.md` 或 `skillbook.json`。  
   - 在 `run_agent` 开头（或执行阶段 system 里）注入「当前策略：…」。  
   - 可选：用简单规则（如 run_python_code 成功/失败）作为「环境 feedback」喂给 Reflector，更稳定。

3. **可选：任务提出时读 Skillbook**  
   - 任务提出阶段的 prompt 里加入「以下策略可供参考：…」，使「出题」也能利用历史教训，更贴近 ACE + Agent0 的结合。

---

## 五、与「只做提示词」的对比

- **只做提示词**：在单 agent 上不断加「必须…」「不要…」，容易冗长、冲突，且行为仍依赖模型自觉。  
- **双阶段 + Skillbook**：  
  - **任务提出**专门负责「决定做什么」，**执行**专门负责「动手做」，职责清晰，便于后续换模型或加规则。  
  - **Reflector/Skillbook** 把「学到什么」显式存下来并注入，而不是塞进系统提示，更可维护、可观测。

这样才是「动 agent 架构」，而不是在提示词工程里打转。两套参考代码都在 `reference_works/`，可按需继续细读具体类与接口。
