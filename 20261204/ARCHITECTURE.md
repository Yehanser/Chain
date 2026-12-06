# 架构设计文档

> 对应代码：`work_1204_SQLTool.py`（567 行）
> 说明：行号以当前版本为准；若后续修改代码，请按函数名检索，行号会随代码变动。

## 一、整体架构

```
┌──────────────────────────────────────────────────────────────┐
│  CLI 入口层  main() / print_node_event()                      │
│  （第 491–567 行）                                             │
└──────────────────────────────┬───────────────────────────────┘
                               │ graph.stream(initial_state(question))
                               ▼
┌──────────────────────────────────────────────────────────────┐
│  编排层  LangGraph StateGraph（第 451–490 行）                  │
│  7 个节点 + 4 条条件边，MemorySaver 保存会话状态                │
└───────┬──────────────────────────────────────────────────────┘
        │
        ▼
┌─────────────────────────────── 节点层（第 168–373 行）──────────┐
│ intent_check → schema_search → sql_generate → sql_validate    │
│       → explain_execute → result_check → answer               │
└───────┬──────────────────────────────────────────────────────┘
        │ 读写
        ▼
┌──────────────────────────────────────────────────────────────┐
│  路由层（第 374–400 行）                                        │
│  route_after_intent / route_after_validate / route_after_result│
└──────────────────────────────────────────────────────────────┘
        │ 调用
        ▼
┌──────────────────────── 工具层（第 401–450 行）────────────────┐
│  extract_sql / normalize_sql / short_error / initial_state    │
└──────────────────────────────────────────────────────────────┘
        │
        ▼
┌────────────── 数据与模型层（第 51–108 行）──────────────────────┐
│  ChatOllama(qwen3.5:4b)  │  SQLAlchemy Engine(MySQL demo_shop) │
│  load_schema / schema_to_text / run_select / run_explain       │
└──────────────────────────────────────────────────────────────┘
```

## 二、模块与代码行号对照

| 模块 | 行号范围 | 内容 |
|---|---|---|
| 文件说明（docstring） | 1–42 | 流程图注释、运行前提、启动方式 |
| ① 配置 | 43–50 | `DB_URL`、`MODEL_NAME`、`OLLAMA_BASE_URL`、`MAX_RETRIES`、`MAX_RESULT_ROWS` |
| ② 模型与数据库连接 | 51–108 | `model` 实例、`engine`、`SCHEMA`、`ALL_TABLES`、4 个函数 |
| ③ 多层 SQL 校验 | 109–148 | `BLOCKED_KEYWORDS` 黑名单、`validate_sql()` |
| ④ 状态定义 | 149–167 | `SQLState(TypedDict)` |
| ⑤ 节点定义 | 168–373 | 5 个 Prompt 常量 + 7 个节点函数 |
| ⑥ 路由函数 | 374–400 | 3 个条件边路由函数 |
| ⑦ 工具函数 | 401–450 | `extract_sql`、`normalize_sql`、`short_error`、`initial_state` |
| ⑧ 组装图 | 451–490 | `StateGraph` 初始化、`add_node`、`add_edge`、`compile` |
| ⑨ 命令行入口 | 491–567 | `NODE_LABELS`、`print_node_event`、`main` |

## 三、函数清单

### ① 配置层（无需函数，只有常量）

| 常量 | 行号 | 含义 |
|---|---|---|
| `DB_URL` | 45 | MySQL 连接串（只读账号 reader，端口 3307） |
| `MODEL_NAME` | 46 | 本地模型 `qwen3.5:4b` |
| `MAX_RETRIES` | 48 | SQL 生成失败后的最大重试次数（默认 2） |
| `MAX_RESULT_ROWS` | 49 | 单次查询最多返回行数（默认 100） |

### ② 模型与数据库连接

| 函数 | 行号 | 签名 | 职责 |
|---|---|---|---|
| `load_schema` | 62–81 | `() -> dict[str, list[dict]]` | 读取所有表的列名、类型、注释 |
| `schema_to_text` | 82–92 | `(tables: list[str]) -> str` | 把表结构拼成给大模型的文本 |
| `run_select` | 93–101 | `(sql: str) -> (columns, rows)` | 执行 SELECT，最多取 `MAX_RESULT_ROWS` 行 |
| `run_explain` | 102–108 | `(sql: str) -> str` | `EXPLAIN` 预检执行计划 |

模块级对象：`model`（ChatOllama，第 52–57 行）、`engine`（SQLAlchemy，第 59 行）、`SCHEMA`（第 76 行）、`ALL_TABLES`（第 77 行）。

### ③ 多层 SQL 校验

| 对象 | 行号 | 职责 |
|---|---|---|
| `BLOCKED_KEYWORDS` | 110–114 | 危险关键字黑名单（写操作、DDL、危险函数） |
| `validate_sql` | 120–147 | 三层校验，返回 `(是否通过, 错误原因)` |

三层校验内部：
- 第 1 层结构层：第 124–130 行（空值、分号、SELECT/WITH 开头）
- 第 2 层安全层：第 132–136 行（关键字黑名单）
- 第 3 层语义层：第 138–144 行（FROM/JOIN 的表是否存在）

### ④ 状态定义

| 类 | 行号 | 职责 |
|---|---|---|
| `SQLState` | 150–166 | 节点间共享的 TypedDict 状态（16 个字段） |

### ⑤ 节点定义

Prompt 常量（第 169–220 行）：

| 常量 | 行号 | 对应节点 |
|---|---|---|
| `INTENT_PROMPT` | 169–177 | intent_check |
| `SCHEMA_PROMPT` | 179–184 | schema_search |
| `GENERATE_PROMPT` | 186–202 | sql_generate |
| `ANSWER_PROMPT` | 204–216 | answer |

节点函数：

| 函数 | 行号 | 职责 | 读状态 | 写状态 |
|---|---|---|---|---|
| `intent_check_node` | 221–247 | 关键词规则 + 模型双重判断 | `question` | `intent_ok`、`intent_msg` |
| `schema_search_node` | 248–266 | 模型选表，兜底全表 | `question` | `selected_tables`、`schema_text` |
| `sql_generate_node` | 267–297 | 生成 SELECT，带上次失败原因 | `question`、`schema_text`、`attempts`、`error_log`、`sql` | `sql`、`attempts`、`error_log` |
| `sql_validate_node` | 298–303 | 调用 `validate_sql` | `sql` | `validate_ok`、`validate_msg` |
| `explain_execute_node` | 304–332 | EXPLAIN + 执行 | `sql` | `explain_text`、`columns`、`rows`、`result_status`、`error_log` |
| `result_check_node` | 333–344 | 区分 ok / empty / error | `result_status`、`rows` | `result_status`、`error_log` |
| `answer_node` | 345–373 | 正常结果让模型总结，其余直接说明 | `intent_ok`、`result_status`、`rows`、`sql`、`attempts`、`error_log` | `answer` |

### ⑥ 路由函数（条件边）

| 函数 | 行号 | 决策逻辑 |
|---|---|---|
| `route_after_intent` | 375–378 | 通过 → `schema_search`；拒绝 → `answer` |
| `route_after_validate` | 380–387 | 通过 → `explain_execute`；失败且次数未用完 → `sql_generate`；否则 → `answer` |
| `route_after_result` | 389–399 | 正常 → `answer`；空结果最多再试 1 次 → `sql_generate`；异常未超限 → `sql_generate`；否则 → `answer` |

### ⑦ 工具函数

| 函数 | 行号 | 职责 |
|---|---|---|
| `extract_sql` | 402–412 | 从模型输出提取 SQL（兼容 markdown 代码块） |
| `normalize_sql` | 414–423 | 全角标点转半角（修 4b 模型常见错误） |
| `short_error` | 425–428 | 压缩异常信息，避免长堆栈进入提示词 |
| `initial_state` | 430–448 | 生成一轮干净的初始状态 |

### ⑧ 组装图

| 语句 | 行号 | 作用 |
|---|---|---|
| `builder = StateGraph(SQLState)` | 452 | 创建状态图 |
| `add_node` × 7 | 454–460 | 注册 7 个节点 |
| `add_edge(START, "intent_check")` | 463 | 入口 |
| 条件边 × 3 | 464–486 | 对应流程图三条分支 |
| `add_edge("schema_search", "sql_generate")` | 469 | Schema 检索 → SQL 生成 |
| `add_edge("sql_generate", "sql_validate")` | 470 | 生成 → 校验 |
| `add_edge("explain_execute", "result_check")` | 482 | 执行 → 结果校验 |
| `add_edge("answer", END)` | 487 | 结束 |
| `graph = builder.compile(checkpointer=MemorySaver())` | 489 | 编译并挂载记忆 |

### ⑨ 命令行入口

| 对象 | 行号 | 职责 |
|---|---|---|
| `NODE_LABELS` | 492–500 | 节点名 → 中文标签（打印用） |
| `print_node_event` | 503–529 | 按节点类型打印关键产出 |
| `main` | 530–561 | 交互循环、stream 事件展示 |
| `if __name__` 入口 | 563–567 | 设置 UTF-8 输出并启动 |

## 四、状态字段流转

| 字段 | 写入节点 | 读取节点 | 说明 |
|---|---|---|---|
| `question` | 初始状态 | 意图校验、Schema 检索、SQL 生成、回答 | 用户原始问题 |
| `intent_ok` / `intent_msg` | intent_check | 路由、answer | 是否通过权限校验 |
| `selected_tables` / `schema_text` | schema_search | SQL 生成 | 检索到的表结构 |
| `sql` | sql_generate | 校验、执行、回答 | 生成的 SQL |
| `validate_ok` / `validate_msg` | sql_validate | 路由、answer | 三层校验结果 |
| `explain_text` / `columns` / `rows` | explain_execute | 结果校验、answer | 执行结果 |
| `result_status` | explain_execute / result_check | 路由、answer | `ok` / `empty` / `error` |
| `attempts` | sql_generate | 路由 | 已生成次数，控制重试 |
| `error_log` | 各失败节点 | 路由、SQL 生成、answer | 失败原因累积（`operator.add`） |
| `answer` | answer | CLI 打印 | 最终回答 |

## 五、节点与流程图对应关系

| 流程图节点 | 代码函数 | 位置 |
|---|---|---|
| 意图/权限校验 | `intent_check_node` | 第 221 行 |
| Schema 检索 | `schema_search_node` | 第 248 行 |
| SQL 生成 | `sql_generate_node` | 第 267 行 |
| 多层 SQL 校验 | `sql_validate_node` | 第 298 行 |
| EXPLAIN + 执行 | `explain_execute_node` | 第 304 行 |
| 结果校验 | `result_check_node` | 第 333 行 |
| 自然语言回答 | `answer_node` | 第 345 行 |

流程图的三条回流分支：

| 分支 | 代码位置 |
|---|---|
| 多层校验失败 → SQL 生成 | `route_after_validate`，第 380 行 |
| 结果空/异常 → SQL 生成 | `route_after_result`，第 389 行 |
| 意图不通过 → 自然语言回答 | `route_after_intent`，第 375 行 |

## 六、扩展点

| 想改什么 | 改哪里 |
|---|---|
| 换模型（如云端 OpenAI/DeepSeek） | 第 52–57 行 `model` 实例 |
| 换数据库 | 第 45 行 `DB_URL` |
| 加表 / 改表结构 | 改 `init/01_init.sql` 后重建容器，`SCHEMA` 自动重新加载 |
| 调整重试次数 | 第 48 行 `MAX_RETRIES` |
| 增加校验规则 | 第 110–114 行黑名单，或 `validate_sql` 第 120 行 |
| 调整回答风格 | 第 204–216 行 `ANSWER_PROMPT` |
