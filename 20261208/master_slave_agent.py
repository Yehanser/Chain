"""主从结构：全程只用 create_agent + 中间件（middleware）。

对照 study_example/主从结构.py：
原版用手写 StateGraph，自己定义 master / tools 两个节点，再用 ToolNode 和 Command
维护 todo 状态；本版两个智能体都用 create_agent 创建，所有编排逻辑全部放进中间件：

    dynamic_prompt   每轮把 todo 看板拼进 system prompt（替代 master() 里手拼 SystemMessage）
    after_model      把模型提交的整份 todo 列表写回 state，并统计"连续几轮没更新 todo"
    before_model     连续 3 轮没更新 todo 时，往对话里追加 <reminder> 提醒
    wrap_model_call  一次回复里只保留第一个工具调用（替代提示词里的"一次只调一个工具"）
    wrap_tool_call   拦截 task，用中间件启动从智能体（从智能体只有查天气和算术，不能派活）

模型：本地 Ollama 的 qwen3.5:4b。
"""

from typing import Any, Callable, Literal

from langchain.agents import create_agent
from langchain.agents.middleware import (
    AgentState,
    ModelRequest,
    ModelResponse,
    after_model,
    before_model,
    dynamic_prompt,
    wrap_model_call,
    wrap_tool_call,
)
from langchain.tools import tool
from langchain.tools.tool_node import ToolCallRequest
from langchain_core.messages import HumanMessage, ToolMessage
from langchain_ollama import ChatOllama
from pydantic import BaseModel, Field
from typing_extensions import NotRequired

# ---------------------------------------------------------------- 模型

model = ChatOllama(model="qwen3.5:4b", base_url="http://127.0.0.1:11434")

PENDING = "pending"
RUNNING = "in_progress"
DONE = "completed"
STATUS_ALIAS = {
    "pending": PENDING,
    "in_progress": RUNNING,
    "completed": DONE,
    "未进行": PENDING,
    "正在进行": RUNNING,
    "完成": DONE,
}


# ---------------------------------------------------------------- 从智能体手里的工具


@tool
def get_weather(city: str) -> str:
    """查询指定城市的当前天气。"""
    data = {
        "北京": "晴，18°C，北风 2 级",
        "上海": "多云，22°C，东风 3 级",
        "广州": "小雨，26°C，南风 2 级",
    }
    return data.get(city, f"{city}：晴，20°C")


@tool
def calculate(expression: str) -> str:
    """计算只含数字和 + - * / 括号的算术表达式。"""
    allowed = set("0123456789+-*/(). ")
    if not expression or any(ch not in allowed for ch in expression):
        return "无法计算：表达式只允许数字和 + - * / 括号"
    return str(eval(expression, {"__builtins__": {}}, {}))


def _to_text(content: Any) -> str:
    """消息内容可能是字符串，也可能是内容块列表，统一取成纯文本。"""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text", "")))
        return "".join(parts)
    return "" if content is None else str(content)


@wrap_tool_call
def sub_tool_logger(
    request: ToolCallRequest,
    handler: Callable[[ToolCallRequest], ToolMessage],
) -> ToolMessage:
    """从智能体的工具调用日志（主对话看不到它的内部过程，只在终端打印）。"""
    name = request.tool_call["name"]
    print(f"  [从] -> {name}({request.tool_call['args']})")
    result = handler(request)
    print(f"  [从] <- {name}: {_to_text(result.content)}")
    return result


SUB_SYSTEM = (
    "你是从智能体。完成交给你的这一项任务，然后用简短中文给出最终答案。"
    "你只能查天气和做算术，不能再派发任务，也不能修改任务列表。"
)


# 从智能体：同样是 create_agent，只给工具，不给 task，所以它无法再派活
worker_agent = create_agent(
    model=model,
    tools=[get_weather, calculate],
    system_prompt=SUB_SYSTEM,
    middleware=[sub_tool_logger],
)


# todo 数据结构

class Todo(BaseModel):
    """一条任务。模型每次提交整份列表，并自己填写状态。"""

    content: str = Field(description="任务内容")
    status: Literal["pending", "in_progress", "completed", "未进行", "正在进行", "完成"] = Field(
        description="pending 未进行，in_progress 正在进行，completed 完成"
    )


def validate_todos(todos: Any) -> list[dict]:
    """整表替换，最多 20 条，只能有一个 in_progress。"""
    if not isinstance(todos, list):
        raise ValueError("todos must be a list")
    if len(todos) > 20:
        raise ValueError("Max 20 todos allowed")

    validated = []
    in_progress_count = 0
    for index, todo in enumerate(todos):
        if isinstance(todo, Todo):
            todo = todo.model_dump()
        if not isinstance(todo, dict):
            raise ValueError(f"todos[{index}] must be an object")
        content = str(todo.get("content", "")).strip()
        status = STATUS_ALIAS.get(str(todo.get("status", PENDING)).strip(), "")
        if not content:
            raise ValueError(f"todos[{index}] requires content")
        if not status:
            raise ValueError(f"todos[{index}] has invalid status '{todo.get('status')}'")
        if status == RUNNING:
            in_progress_count += 1
        validated.append({"content": content, "status": status})

    if in_progress_count > 1:
        raise ValueError("Only one todo can be in_progress at a time")
    return validated


def render_todos(todos: list[dict]) -> str:
    if not todos:
        return "No todos."
    lines = []
    for todo in todos:
        marker = {PENDING: "[ ]", RUNNING: "[>]", DONE: "[x]"}[todo["status"]]
        lines.append(f"{marker} {todo['content']}")
    done = sum(todo["status"] == DONE for todo in todos)
    lines.append(f"\n({done}/{len(todos)} completed)")
    return "\n".join(lines)


class DuoState(AgentState):
    """在 AgentState 的 messages 之外，额外记两份状态。"""

    todos: NotRequired[list[dict]]
    rounds_since_todo: NotRequired[int]


# 主智能体的工具
# 工具只负责"给模型看的那句返回文字"，真正的状态写入交给 after_model 中间件。


@tool
def todo_write(todos: list[Todo]) -> str:
    """提交完整任务列表并更新每项状态。根据最新执行结果改写整表，不要只改一条。"""
    try:
        return render_todos(validate_todos(todos))
    except ValueError as exc:
        return f"Error: {exc}"


@tool
def task(prompt: str) -> str:
    """用全新对话启动从智能体，只把最终文字交回主对话。prompt 必须自包含，从智能体看不到主对话。"""
    # 真正的派发在下面的 delegate_task 中间件里，这里只是给模型注册的函数签名。
    return "Error: task 必须由中间件派发"


# 中间件


@dynamic_prompt
def master_prompt(request: ModelRequest) -> str:
    """每轮调用模型前，把最新的 todo 看板拼到 system prompt 后面。"""
    base = _to_text(request.system_message.content) if request.system_message else ""
    todos = list((request.state or {}).get("todos") or [])
    return f"{base}\n\n当前任务列表：\n{render_todos(todos)}"


@after_model(state_schema=DuoState)
def todo_board(state: DuoState, runtime: Any) -> dict | None:
    """模型每回复一次：提交了 todo_write 就落库并清零计数，否则计数 +1。"""
    messages = list(state.get("messages") or [])
    last = messages[-1] if messages else None
    calls = [call for call in (getattr(last, "tool_calls", None) or [])
             if call.get("name") == "todo_write"]

    if not calls:
        return {"rounds_since_todo": int(state.get("rounds_since_todo") or 0) + 1}

    try:
        validated = validate_todos((calls[0].get("args") or {}).get("todos") or [])
    except ValueError as exc:
        # 校验失败不写状态，todo_write 自己会把错误文字返回给主智能体
        print(f"[中间件] todo_write 校验失败：{exc}")
        return None

    print("[中间件] todo 列表已写回 state")
    return {"todos": validated, "rounds_since_todo": 0}


@before_model(state_schema=DuoState)
def todo_nag(state: DuoState, runtime: Any) -> dict | None:
    """连续 3 轮没有更新 todo 时，在下一次调用模型前追加一条提醒。"""
    if int(state.get("rounds_since_todo") or 0) < 3:
        return None
    print("[中间件] 连续 3 轮没有更新 todo，插入 <reminder>")
    return {
        "messages": [HumanMessage(content="<reminder>Update your todos.</reminder>")],
        "rounds_since_todo": 0,
    }


@wrap_model_call
def single_tool_call(
    request: ModelRequest,
    handler: Callable[[ModelRequest], ModelResponse],
) -> ModelResponse:
    """模型一次回复里给了多个工具调用时，只保留第一个。"""
    response = handler(request)

    kept = []
    changed = False
    for message in response.result:
        calls = list(getattr(message, "tool_calls", None) or [])
        if len(calls) > 1:
            print(f"[中间件] 一次回复有 {len(calls)} 个工具调用，只保留 {calls[0]['name']}")
            message = message.model_copy(update={"tool_calls": calls[:1], "invalid_tool_calls": []})
            changed = True
        kept.append(message)

    if not changed:
        return response
    return ModelResponse(result=kept, structured_response=response.structured_response)


def _state_of(request: ToolCallRequest) -> dict:
    """不同小版本里 ToolCallRequest 取 state 的位置略有差异，这里做个兜底。"""
    state = getattr(request, "state", None)
    if state is None:
        state = getattr(getattr(request, "runtime", None), "state", None)
    return state or {}


@wrap_tool_call
def delegate_task(
    request: ToolCallRequest,
    handler: Callable[[ToolCallRequest], ToolMessage],
) -> ToolMessage:
    """拦截 task：校验 todo 状态后调用从智能体，只把最终文字交回主对话。"""
    if request.tool_call.get("name") != "task":
        return handler(request)

    tool_call_id = request.tool_call.get("id") or ""
    prompt = str((request.tool_call.get("args") or {}).get("prompt") or "").strip()
    if not prompt:
        return ToolMessage(content="Error: prompt is required", tool_call_id=tool_call_id)

    todos = list(_state_of(request).get("todos") or [])
    running = [item for item in todos if item["status"] == RUNNING]
    if len(running) != 1:
        if not running:
            return ToolMessage(
                content="没有 in_progress 的任务。请先用 todo_write 把一项标为 in_progress。",
                tool_call_id=tool_call_id,
            )
        return ToolMessage(content="in_progress 的任务超过一个，无法执行。", tool_call_id=tool_call_id)

    print(f"\n[中间件] 派给从智能体：{prompt}")
    try:
        result = worker_agent.invoke(
            {"messages": [HumanMessage(content=prompt)]},
            config={"recursion_limit": 60},
        )
    except Exception as exc:  # 本地小模型可能超时/格式错，退化成一条错误文字
        print(f"[中间件] 从智能体执行失败：{exc}")
        return ToolMessage(content=f"Error: 从智能体执行失败：{exc}", tool_call_id=tool_call_id)

    final = _final_text(result["messages"])
    print("[中间件] 从智能体返回最终文字")
    return ToolMessage(content=final, tool_call_id=tool_call_id)


def _final_text(messages: list) -> str:
    """子智能体内部的工具过程不返回，只取最后一条没有工具调用的回复。"""
    for message in reversed(messages):
        if getattr(message, "tool_calls", None):
            continue
        if getattr(message, "type", "") == "ai":
            text = _to_text(getattr(message, "content", ""))
            if text.strip():
                return text
    return "(no summary)"


# 主智能体

MASTER_PROMPT = """你是主智能体，自己不查天气、不算数。
用 todo_write 维护任务列表。每次调用都提交完整列表，每一项包含 content 和 status。
status 只能是 pending（未进行）、in_progress（正在进行）、completed（完成）。
同时只能有一个 in_progress。列表最多 20 项。
用 task 把当前 in_progress 的任务派给从智能体。从智能体有一份全新对话，只能查天气和做算术，不能再调用 task，也不能改任务列表。你只能看到它的最终文字，看不到它的工具过程。

规则：
- 多步任务开始前，先 todo_write。一项设为 in_progress，其余设为 pending。
- 然后调用 task。prompt 必须自包含：从智能体看不到主对话，前面已经得到的数字要写进 prompt。
- 看到最终文字后，再 todo_write 提交整表。结果足够就改为 completed，并把下一项改为 in_progress；结果不够就改回 pending。
- 一次回复里只调用一个工具。
- 如果收到 <reminder>Update your todos.</reminder>，下一动作必须是 todo_write。
- 全部 completed 后，用中文汇总最终答案，不要再调用工具。
"""

master_agent = create_agent(
    model=model,
    tools=[todo_write, task],
    system_prompt=MASTER_PROMPT,
    middleware=[
        master_prompt,      # 动态注入 todo 看板
        todo_board,         # after_model：写回 todos、统计轮次
        todo_nag,           # before_model：连续 3 轮提醒
        single_tool_call,   # 一次回复只保留一个工具调用
        delegate_task,      # task -> 从智能体
    ],
    state_schema=DuoState,
)


# ---------------------------------------------------------------- 运行

def _show(message: Any) -> None:
    tool_calls = getattr(message, "tool_calls", None)
    if tool_calls:
        for call in tool_calls:
            print(f"  -> {call['name']}({call['args']})")
        return
    if getattr(message, "type", "") == "tool":
        print(f"  <- {getattr(message, 'name', '')}: {_to_text(message.content)}")
        return
    text = _to_text(getattr(message, "content", ""))
    if text.strip():
        print(f"  {text}")


if __name__ == "__main__":
    question = "北京今天天气怎么样？如果气温是数字，再帮我算气温乘以 2 是多少。"

    for event in master_agent.stream(
        {
            "messages": [HumanMessage(content=question)],
            "todos": [],
            "rounds_since_todo": 0,
        },
        stream_mode="updates",
        config={"recursion_limit": 60},
    ):
        for node, update in event.items():
            print(f"\n[{node}]")
            if isinstance(update, dict):
                if "todos" in update and update["todos"] is not None:
                    print(render_todos(update["todos"]))
                for message in update.get("messages") or []:
                    _show(message)
