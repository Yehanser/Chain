"""
使用 LangGraph + LangChain 开发 SQL 查询工具
=================================================

流程图（课件截图）：
    用户问题
      ↓
    意图/权限校验 ──(不通过)──────────────→ 自然语言回答
      ↓
    Schema 检索
      ↓
    SQL 生成 ←───────────(失败)───────────┐
      ↓                                  │
    多层 SQL 校验 ──(失败)────────────────┤
      ↓                                  │
    EXPLAIN + 执行                       │
      ↓                                  │
    结果校验 ──(空/异常)───────────────────┘
      ↓
    自然语言回答 → 结束

运行前确保：
    1. 在 20261204 目录执行：docker compose up -d（MySQL 监听 3307 端口）
    2. 本机 Ollama 已启动：ollama serve
    3. 已拉取模型：ollama pull qwen3.5:4b

启动方式：
    .\\.venv\\Scripts\\python.exe .\\work_1204_SQLTool.py
"""

import json
import operator
import re
import sys
from typing import Annotated, Any, TypedDict

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_ollama import ChatOllama
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from sqlalchemy import create_engine, inspect, text

# ================= 1. 配置 =================
# 只读账号：数据库层就拒绝写操作，作为最后一道防线
DB_URL = "mysql+pymysql://reader:reader123456@127.0.0.1:3307/demo_shop?charset=utf8mb4"
MODEL_NAME = "qwen3.5:4b"
OLLAMA_BASE_URL = "http://127.0.0.1:11434"
MAX_RETRIES = 2          # SQL 生成最多重试次数（总计尝试 MAX_RETRIES + 1 次）
MAX_RESULT_ROWS = 100    # 单次查询最多取回行数，防止结果爆炸

# ================= 2. 模型与数据库连接 =================
model = ChatOllama(
    model=MODEL_NAME,
    base_url=OLLAMA_BASE_URL,
    temperature=0,
    num_ctx=8192,
)

engine = create_engine(DB_URL, pool_pre_ping=True)


def load_schema() -> dict[str, list[dict[str, str]]]:
    """读取库中所有表的结构（列名、类型、注释），供 Schema 检索和 SQL 生成使用"""
    inspector = inspect(engine)
    schema: dict[str, list[dict[str, str]]] = {}
    for table in inspector.get_table_names():
        schema[table] = [
            {
                "name": col["name"],
                "type": str(col["type"]),
                "comment": col.get("comment") or "",
            }
            for col in inspector.get_columns(table)
        ]
    return schema


SCHEMA = load_schema()
ALL_TABLES = list(SCHEMA.keys())


def schema_to_text(tables: list[str]) -> str:
    """把选中的表结构拼成给大模型的文本"""
    lines: list[str] = []
    for table in tables:
        lines.append(f"表 {table}：")
        for col in SCHEMA[table]:
            comment = f"  -- {col['comment']}" if col["comment"] else ""
            lines.append(f"  - {col['name']} {col['type']}{comment}")
    return "\n".join(lines)


def run_select(sql: str) -> tuple[list[str], list[dict[str, Any]]]:
    """执行 SELECT 并返回 (列名, 行数据)，最多取 MAX_RESULT_ROWS 行"""
    with engine.connect() as conn:
        result = conn.execute(text(sql))
        columns = list(result.keys())
        rows = [dict(row._mapping) for row in result.fetchmany(MAX_RESULT_ROWS)]
    return columns, rows


def run_explain(sql: str) -> str:
    """用 EXPLAIN 预检 SQL 的执行计划，语法/表列错误会在这里暴露"""
    with engine.connect() as conn:
        rows = conn.execute(text("EXPLAIN " + sql)).fetchall()
    return "\n".join(str(tuple(row)) for row in rows)


# ================= 3. 多层 SQL 校验 =================
# 第 1 层：结构层 —— 必须是单条 SELECT / WITH 查询
# 第 2 层：安全层 —— 禁止任何写操作、DDL、危险函数
# 第 3 层：语义层 —— FROM / JOIN 引用的表必须真实存在
BLOCKED_KEYWORDS = [
    "insert", "update", "delete", "drop", "alter", "truncate", "create",
    "grant", "revoke", "replace", "call", "load", "outfile", "sleep",
    "benchmark", "information_schema", "mysql",
]


def validate_sql(sql: str) -> tuple[bool, str]:
    """三层静态校验，返回 (是否通过, 错误原因)"""
    s = sql.strip().rstrip(";").strip()

    # ---- 第 1 层：结构层 ----
    if not s:
        return False, "SQL 为空"
    if ";" in s:
        return False, "不允许多条语句（SQL 中出现分号）"
    if not re.match(r"(?is)^(select|with)\b", s):
        return False, "只允许 SELECT / WITH 查询，禁止写操作和 DDL"

    # ---- 第 2 层：安全层 ----
    lowered = s.lower()
    for keyword in BLOCKED_KEYWORDS:
        if re.search(rf"\b{keyword}\b", lowered):
            return False, f"SQL 包含被禁止的关键字：{keyword}"

    # ---- 第 3 层：语义层 ----
    used_tables = set()
    for match in re.finditer(r"\b(?:from|join)\s+`?([a-zA-Z_][\w]*)`?", lowered):
        used_tables.add(match.group(1))
    unknown = [t for t in used_tables if t not in SCHEMA]
    if unknown:
        return False, f"引用了不存在的表：{', '.join(unknown)}，可用表：{', '.join(ALL_TABLES)}"

    return True, ""


# ================= 4. 状态定义 =================
class SQLState(TypedDict):
    question: str                 # 用户原始问题
    intent_ok: bool               # 意图/权限是否通过
    intent_msg: str               # 拒绝原因
    selected_tables: list[str]    # Schema 检索选出的表
    schema_text: str              # 交给 SQL 生成的结构描述
    sql: str                      # 生成的 SQL
    validate_ok: bool             # 多层校验是否通过
    validate_msg: str             # 校验失败原因
    explain_text: str             # EXPLAIN 结果
    columns: list[str]            # 查询结果列名
    rows: list[dict]              # 查询结果行
    result_status: str            # ok / empty / error
    answer: str                   # 最终自然语言回答
    attempts: int                 # SQL 生成次数
    error_log: Annotated[list[str], operator.add]   # 每次失败原因，供下一轮生成参考


# ================= 5. 节点定义 =================
INTENT_PROMPT = """你是一个数据库查询助手的权限校验器。
用户问题：{question}

判断这个问题能否翻译成对数据库的只读 SELECT 查询：
- 如果是查询、统计、分析数据，输出一行：ALLOW
- 如果是修改、删除、写入、建表、改权限，或与数据库无关，输出一行：DENY: 简短原因

只输出一行，不要解释，不要加标点。"""

SCHEMA_PROMPT = """数据库中有以下表：
{table_list}

用户问题：{question}

请列出回答该问题需要用到哪些表，只输出表名，用英文逗号分隔，不要输出其他内容。"""

GENERATE_PROMPT = """你是一个严谨的 MySQL SQL 生成器。

数据库结构：
{schema}

{retry_hint}
用户问题：{question}

要求：
1. 只输出一条 SELECT 语句，不要解释，不要用 markdown 代码块
2. 只能使用上面列出的表和列
3. 聚合查询要写 GROUP BY，中文别名不要加引号
4. 必须使用英文半角标点（逗号 , 括号 () 冒号 :），禁止使用中文全角标点
5. 不要以分号结尾"""

ANSWER_PROMPT = """你是一个数据分析助手。请根据下面的查询结果，用简洁的中文回答用户的问题。

用户问题：{question}
执行的 SQL：{sql}
查询结果（列名与数据）：
{result}

要求：
1. 只依据查询结果回答，不要编造数据
2. 城市、姓名、商品名称等取值必须原样照抄查询结果中的文字，禁止替换、翻译或改写
3. 结果为空就直说没有数据
4. 直接给结论，必要时用列表"""


# 破坏性意图关键词：小模型判断不可靠，先用规则兜底
DENY_KEYWORDS = [
    "删除", "删掉", "清空", "更新", "修改", "插入", "写入", "建表", "改表", "改库",
    "drop", "delete", "update", "insert", "truncate", "alter", "create", "grant",
]


def intent_check_node(state: SQLState) -> dict:
    """意图/权限校验：先用规则拦截破坏性请求，再让模型判断模糊情况"""
    lowered = state["question"].lower()
    for keyword in DENY_KEYWORDS:
        if keyword in lowered:
            return {
                "intent_ok": False,
                "intent_msg": f"检测到写操作/破坏性意图（含“{keyword}”），本工具仅支持只读查询",
            }

    prompt = INTENT_PROMPT.format(question=state["question"])
    try:
        response = model.invoke([HumanMessage(content=prompt)])
        decision = response.content.strip()
    except Exception as exc:  # 模型不可用时放行，交给后续节点处理
        return {"intent_ok": True, "intent_msg": "", "error_log": [f"意图校验模型异常，已放行：{exc}"]}

    upper = decision.upper()
    if upper.startswith("ALLOW"):
        return {"intent_ok": True, "intent_msg": ""}
    if upper.startswith("DENY"):
        reason = decision[4:].lstrip(": ：").strip() or "该问题不在只读查询范围内"
        return {"intent_ok": False, "intent_msg": reason}
    # 兜底：模型没按格式输出，视为通过
    return {"intent_ok": True, "intent_msg": ""}


def schema_search_node(state: SQLState) -> dict:
    """Schema 检索：让模型挑出相关表，挑不出来就退化为全表"""
    table_list = "\n".join(f"- {t}：{', '.join(c['name'] for c in SCHEMA[t])}" for t in ALL_TABLES)
    prompt = SCHEMA_PROMPT.format(table_list=table_list, question=state["question"])
    selected: list[str] = []
    try:
        response = model.invoke([HumanMessage(content=prompt)])
        text = response.content.lower()
        selected = [t for t in ALL_TABLES if re.search(rf"\b{t}\b", text)]
    except Exception:
        selected = []

    if not selected:
        selected = ALL_TABLES
    # 按库中原始顺序排列，保证提示稳定
    selected = [t for t in ALL_TABLES if t in selected]
    return {"selected_tables": selected, "schema_text": schema_to_text(selected)}


def sql_generate_node(state: SQLState) -> dict:
    """SQL 生成：带历史失败原因，便于小模型自我修正"""
    attempts = state.get("attempts", 0) + 1
    errors = state.get("error_log", [])
    retry_hint = ""
    if errors:
        retry_hint = (
            "上一次生成的 SQL 有问题，请务必修正：\n"
            f"- 上一次 SQL：{state.get('sql', '')}\n"
            f"- 失败原因：{errors[-1]}\n"
        )

    prompt = GENERATE_PROMPT.format(
        schema=state["schema_text"],
        retry_hint=retry_hint,
        question=state["question"],
    )
    try:
        response = model.invoke([HumanMessage(content=prompt)])
        sql = extract_sql(response.content)
    except Exception as exc:
        return {"sql": "", "attempts": attempts, "error_log": [f"SQL 生成模型异常：{exc}"]}

    if not sql:
        # 模型没按格式输出（可能是思考内容占满了输出），把原始内容记录下来便于下一轮修正
        raw = str(response.content).replace("\n", " ")[:120]
        return {"sql": "", "attempts": attempts, "error_log": [f"模型未返回有效 SQL，原始输出：{raw!r}"]}

    return {"sql": sql, "attempts": attempts}


def sql_validate_node(state: SQLState) -> dict:
    """多层 SQL 校验：结构层 → 安全层 → 语义层"""
    ok, message = validate_sql(state.get("sql", ""))
    return {"validate_ok": ok, "validate_msg": message}


def explain_execute_node(state: SQLState) -> dict:
    """EXPLAIN + 执行：先看执行计划，再真正查询"""
    sql = state["sql"]
    try:
        explain_text = run_explain(sql)
    except Exception as exc:
        return {
            "result_status": "error",
            "explain_text": "",
            "error_log": [f"EXPLAIN 失败（SQL 语法或表列有误）：{short_error(exc)}"],
        }

    try:
        columns, rows = run_select(sql)
    except Exception as exc:
        return {
            "result_status": "error",
            "explain_text": explain_text,
            "error_log": [f"查询执行失败：{short_error(exc)}"],
        }

    return {
        "explain_text": explain_text,
        "columns": columns,
        "rows": rows,
        "result_status": "ok",
    }


def result_check_node(state: SQLState) -> dict:
    """结果校验：区分正常 / 空结果 / 执行异常"""
    if state.get("result_status") == "error":
        return {"result_status": "error"}
    if not state.get("rows"):
        return {
            "result_status": "empty",
            "error_log": ["查询结果为空，可能是过滤条件过严或表里没有对应数据"],
        }
    return {"result_status": "ok"}


def answer_node(state: SQLState) -> dict:
    """自然语言回答：结果正常时让模型总结，其余情况直接给出说明"""
    if not state.get("intent_ok", True):
        return {"answer": f"抱歉，无法处理该问题：{state.get('intent_msg', '')}"}

    status = state.get("result_status", "")
    if status == "ok":
        preview = json.dumps(state.get("rows", [])[:20], ensure_ascii=False, default=str)
        prompt = ANSWER_PROMPT.format(
            question=state["question"],
            sql=state.get("sql", ""),
            result=preview,
        )
        try:
            response = model.invoke([HumanMessage(content=prompt)])
            return {"answer": response.content.strip()}
        except Exception as exc:
            return {"answer": f"查询成功，但生成回答失败：{exc}"}

    if status == "empty":
        return {"answer": "没有查询到符合条件的数据。"}

    error_text = state.get("error_log", [])[-1:] or [state.get("validate_msg", "未知错误")]
    detail = "\n".join(error_text)
    return {
        "answer": f"查询未能完成（已尝试 {state.get('attempts', 0)} 次）。\n最后一次错误：{detail}"
    }


# ================= 6. 路由函数（对应流程图的条件边） =================
def route_after_intent(state: SQLState) -> str:
    """意图校验：通过去检索 Schema，不通过直接回答"""
    return "schema_search" if state["intent_ok"] else "answer"


def route_after_validate(state: SQLState) -> str:
    """多层校验：通过去执行；失败且还有重试次数就回 SQL 生成，否则结束"""
    if state["validate_ok"]:
        return "explain_execute"
    if state.get("attempts", 0) <= MAX_RETRIES:
        return "sql_generate"
    return "answer"


def route_after_result(state: SQLState) -> str:
    """结果校验：正常去回答；空/异常时回 SQL 生成，但空结果只给一次修正机会"""
    if state["result_status"] == "ok":
        return "answer"
    if state["result_status"] == "empty":
        # 条件写错时重试有意义，但同一条 SQL 反复查空只会浪费时间，最多再试一次
        return "sql_generate" if state.get("attempts", 0) < 2 else "answer"
    if state.get("attempts", 0) <= MAX_RETRIES:
        return "sql_generate"
    return "answer"


# ================= 7. 工具函数 =================
def extract_sql(text: str) -> str:
    """从模型输出中提取 SQL，兼容 markdown 代码块和额外解释"""
    content = text.strip()
    block = re.search(r"```(?:sql)?\s*(.*?)```", content, re.S | re.I)
    if block:
        content = block.group(1)
    match = re.search(r"(?is)\b(select|with)\b.*", content)
    if match:
        content = match.group(0)
    return normalize_sql(content)


def normalize_sql(sql: str) -> str:
    """小模型容易输出中文全角标点，这里统一成半角，避免 MySQL 语法错误"""
    sql = sql.strip().rstrip(";").strip()
    for fullwidth, halfwidth in [
        ("，", ","), ("（", "("), ("）", ")"), ("：", ":"), ("；", ";"),
        ("“", "'"), ("”", "'"), ("‘", "'"), ("’", "'"),
    ]:
        sql = sql.replace(fullwidth, halfwidth)
    return sql


def short_error(exc: Exception) -> str:
    """压缩异常信息，避免大段 SQLAlchemy 报错进入提示和最终回答"""
    return str(exc).split("\n")[0][:300]


def initial_state(question: str) -> SQLState:
    """每一轮对话都从干净的初始状态开始，避免上一轮的字段残留"""
    return {
        "question": question,
        "intent_ok": True,
        "intent_msg": "",
        "selected_tables": [],
        "schema_text": "",
        "sql": "",
        "validate_ok": False,
        "validate_msg": "",
        "explain_text": "",
        "columns": [],
        "rows": [],
        "result_status": "",
        "answer": "",
        "attempts": 0,
        "error_log": [],
    }


# ================= 8. 组装图 =================
builder = StateGraph(SQLState)

builder.add_node("intent_check", intent_check_node)
builder.add_node("schema_search", schema_search_node)
builder.add_node("sql_generate", sql_generate_node)
builder.add_node("sql_validate", sql_validate_node)
builder.add_node("explain_execute", explain_execute_node)
builder.add_node("result_check", result_check_node)
builder.add_node("answer", answer_node)

# 主链路：用户问题 → 意图校验 → Schema 检索 → SQL 生成 → 多层校验
builder.add_edge(START, "intent_check")
builder.add_conditional_edges(
    "intent_check",
    route_after_intent,
    {"schema_search": "schema_search", "answer": "answer"},
)
builder.add_edge("schema_search", "sql_generate")
builder.add_edge("sql_generate", "sql_validate")

# 多层校验失败 → 回到 SQL 生成重试
builder.add_conditional_edges(
    "sql_validate",
    route_after_validate,
    {"explain_execute": "explain_execute", "sql_generate": "sql_generate", "answer": "answer"},
)

# 执行 → 结果校验 → 空/异常回 SQL 生成，正常则回答
builder.add_edge("explain_execute", "result_check")
builder.add_conditional_edges(
    "result_check",
    route_after_result,
    {"answer": "answer", "sql_generate": "sql_generate"},
)
builder.add_edge("answer", END)

graph = builder.compile(checkpointer=MemorySaver())


# ================= 9. 命令行入口 =================
NODE_LABELS = {
    "intent_check": "🛡️ 意图/权限校验",
    "schema_search": "🔍 Schema 检索",
    "sql_generate": "✍️ SQL 生成",
    "sql_validate": "🧱 多层 SQL 校验",
    "explain_execute": "⚡ EXPLAIN + 执行",
    "result_check": "📋 结果校验",
    "answer": "💬 自然语言回答",
}


def print_node_event(node: str, output: dict) -> None:
    """打印每个节点的产出，方便观察流程图是怎么走的"""
    print(f"\n[{NODE_LABELS.get(node, node)}]")
    if node == "intent_check":
        print(f"   通过: {output.get('intent_ok')}  说明: {output.get('intent_msg') or '-'}")
    elif node == "schema_search":
        print(f"   选中表: {output.get('selected_tables')}")
    elif node == "sql_generate":
        print(f"   第 {output.get('attempts')} 次生成: {output.get('sql') or '（空）'}")
        for item in output.get("error_log") or []:
            print(f"   ⚠️ {item}")
    elif node == "sql_validate":
        print(f"   通过: {output.get('validate_ok')}  原因: {output.get('validate_msg') or '-'}")
    elif node == "explain_execute":
        print(f"   状态: {output.get('result_status')}  行数: {len(output.get('rows') or [])}")
        if output.get("explain_text"):
            print(f"   EXPLAIN: {output['explain_text'][:120]}")
        for item in output.get("error_log") or []:
            print(f"   ⚠️ {item}")
    elif node == "result_check":
        print(f"   结果状态: {output.get('result_status')}")
        for item in output.get("error_log") or []:
            print(f"   ⚠️ {item}")
    elif node == "answer":
        print(f"   回答: {output.get('answer')}")


def main() -> None:
    config = {"configurable": {"thread_id": "sql-demo"}, "recursion_limit": 50}

    print("=" * 60)
    print(f"SQL 查询工具已启动 | 模型: {MODEL_NAME} | 库: demo_shop")
    print(f"可用表: {', '.join(ALL_TABLES)}")
    print("输入问题开始查询，输入 exit / 退出 结束")
    print("=" * 60)

    while True:
        question = input("\n你: ").strip()
        if question.lower() in {"exit", "quit", "退出"}:
            print("再见！")
            break
        if not question:
            continue

        try:
            final_state: SQLState | None = None
            for event in graph.stream(
                initial_state(question),
                config=config,
                stream_mode="updates",
            ):
                for node, output in event.items():
                    print_node_event(node, output)
                    final_state = output
            if not final_state or not final_state.get("answer"):
                print("\n[结果] 本轮没有产生回答，请检查上面的节点输出。")
        except Exception as exc:
            print(f"\n[错误] {exc}")


if __name__ == "__main__":
    # Windows 控制台默认可能是 GBK，统一成 utf-8 避免中文乱码
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
