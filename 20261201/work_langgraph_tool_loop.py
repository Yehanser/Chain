from langchain_ollama import ChatOllama
from langchain_core.prompts import ChatPromptTemplate,MessagesPlaceholder
from pydantic import BaseModel, Field
from langchain_core.messages import HumanMessage, ToolMessage, SystemMessage
from langchain_core.tools import tool


from typing import TypedDict, Annotated
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver

from langgraph.graph.message import add_messages  # 没讲，作用是自动追加+去重


# 工具定义
class GetWeatherInput(BaseModel):
    city: str = Field(description="城市名称")  # 疑问


class AddInput(BaseModel):
    a: int = Field(description="第一个数")
    b: int = Field(description="第二个数")


@tool(args_schema=GetWeatherInput)
def get_weather(city) -> str:
    """获取城市天气"""
    return f"{city}天气晴朗"  # 疑问

@tool(args_schema=AddInput)
def add(a, b) -> int:
    """相加"""
    return a + b


# 模型与工具调用
model = ChatOllama(model="qwen3.5:4b", base_url="127.0.0.1:11434")
model_with_tools = model.bind_tools([get_weather, add])


# 工具分发
def run_tool(tool_name: str, parameters: dict) -> str:
    if tool_name == "get_weather":
        result = get_weather.invoke(parameters)
        return f"{parameters["city"]}天气{result}"
    if tool_name == "add":
        result = add.invoke(parameters)
        return f"{parameters["a"]}和{parameters["b"]}相加等于{result}"


# state契约
# 节点数据类型契约，只要字典，并且字典要遵循这些规则：
# key 是字段名字符串 "messages"，value 是消息列表，Annotated 负责规定这个列表怎么被合并
class AgentState(TypedDict):
    messages: Annotated[list, add_messages]


# agent节点
SYSTEN_PROMPT = "你是一个AI助理，帮助用户解决问题。需要时可以调用工具"

def agent_node(state: AgentState):
    msgs = [SystemMessage(content=SYSTEN_PROMPT)] + state["messages"]
    return {"messages": [model_with_tools.invoke(msgs)]}


def tools_node(state: AgentState):
    last = state["messages"][-1]
    outputs = []
    for tc in last.tool_calls:
        try:
            result = run_tool(tc["name"], tc["args"])
        except Exception as e:
            result = f"Error: {e}"
        outputs.append(ToolMessage(content=str(result), tool_call_id=tc["id"]))
    return {"messages": outputs}


def should_continue(state: AgentState):
    return "tools" if getattr(state["messages"][-1], "tool_calls", None) else END


# 组装图
builder = StateGraph(AgentState)
builder.add_node("agent", agent_node)
builder.add_node("tools", tools_node)
builder.add_edge(START, "agent")
builder.add_conditional_edges("agent", should_continue, {"tools": "tools", END: END})
builder.add_edge("tools", "agent")

graph = builder.compile(checkpointer=MemorySaver())


# 多论对话
config = {"configurable": {"thread_id": "user-001"}}

while True:
    user_input = input("你: ").strip()
    if user_input.lower() in {"exit", "quit"}:
        break

    try:
        result = graph.invoke(
            {"messages": [HumanMessage(content=user_input)]},
            config={**config, "recursion_limit": 20},
        )
        print(f"AI: {result['messages'][-1].content}")
    except Exception as e:
        print(f"[错误] {e}")


































































































