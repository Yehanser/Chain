from langchain_ollama import ChatOllama
from langchain_core.prompts import ChatPromptTemplate,MessagesPlaceholder
from pydantic import BaseModel, Field
from langchain_core.messages import HumanMessage, ToolMessage, SystemMessage
from langchain_core.tools import tool


from langgraph.graph import StateGraph, MessagesState, START, END
from langgraph.checkpoint.memory import MemorySaver



# 工具定义
class GetWeatherInput(BaseModel):
    city: str = Field(description="城市名称")  


class AddInput(BaseModel):
    a: int = Field(description="第一个数")
    b: int = Field(description="第二个数")


@tool(args_schema=GetWeatherInput)
def get_weather(city) -> str:
    """获取城市天气"""
    return f"{city}天气晴朗"

@tool(args_schema=AddInput)
def add(a, b) -> int:
    """相加"""
    return a + b


# 模型与工具调用
model = ChatOllama(model="qwen3.5:4b", base_url="127.0.0.1:11434")
tools = [get_weather, add]
model_with_tools = model.bind_tools(tools)


# 工具分发
def run_tool(tool_name: str, parameters: dict) -> str:
    if tool_name == "get_weather":
        result = get_weather.invoke(parameters)
        return f"{result}"
    if tool_name == "add":
        result = add.invoke(parameters)
        return f"{parameters['a']}和{parameters['b']}相加等于{result}"



# state契约
# 节点数据类型契约，只要字典，并且字典要遵循这些规则：
# key 是字段名字符串 "messages"，value 是消息列表，Annotated 负责规定这个列表怎么被合并
from langgraph.graph import add_messages
from typing import TypedDict, Annotated
class MessagesState(TypedDict):
    messages: Annotated[list, add_messages]
"""
也就是官方的MessagesState包
"""


# agent节点
chat_prompt = ChatPromptTemplate.from_messages([
    ("system", "你是一个AI助理，帮助用户解决问题。需要时可以调用工具。"),
    MessagesPlaceholder(variable_name="messages"),
])
chain = chat_prompt | model_with_tools
def agent_node(state: MessagesState):

    response = chain.invoke({
        "messages": state["messages"],
    })
    return {"messages": [response]}


def tools_node(state: MessagesState):
    """工具节点，也可以直接调用langgraph.prebuilt的ToolNode"""
    last = state["messages"][-1]
    outputs = []
    for tc in last.tool_calls:
        try:
            result = run_tool(tc["name"], tc["args"])
        except Exception as e:
            result = f"Error: {e}"
        outputs.append(ToolMessage(content=str(result), tool_call_id=tc["id"]))
    return {"messages": outputs}


def continue_use_tool(state: MessagesState):
    """是否继续使用工具，也可以直接调用langgraph.prebuilt的tools_condition"""
    return "tools" if getattr(state["messages"][-1], "tool_calls", None) else END


# 组装图
builder = StateGraph(MessagesState)
builder.add_node("agent", agent_node)
builder.add_node("tools", tools_node)
builder.add_edge(START, "agent")
builder.add_conditional_edges("agent", 
                              continue_use_tool, 
                              {"tools": "tools", END: END})
builder.add_edge("tools", "agent")

graph = builder.compile(checkpointer=MemorySaver())


# 多论对话
config = {"configurable": {"thread_id": "user-001"}}

while True:
    user_input = input("你: ").strip()
    if user_input.lower() in {"exit", "quit", "退出"}:
        break

    try:
        # 对话
        result = graph.invoke(
            {"messages": [HumanMessage(content=user_input)]},
            config={**config, "recursion_limit": 20},
        )
        print(f"AI: {result['messages'][-1].content}")

        # # 内部过程
        # for event in graph.stream(
        #     {"messages": [HumanMessage(content=user_input)]},
        #     config={**config, "recursion_limit": 20},
        #     stream_mode="updates", 
        # ):
        #     for node_name, output in event.items():
        #         print(f"👉 经过节点: {node_name}")
        #         if "messages" in output:
        #             # 遍历消息，只提取content出来，看起来直观
        #             # 也可以直接输出output，但是id,content都出来了
        #             for msg in output["messages"]:
        #                 print(f"   消息类型: {type(msg).__name__}")
        #                 if hasattr(msg, "tool_calls") and msg.tool_calls:
        #                     print(f"   🔥 发现工具请求: {msg.tool_calls}")
        #                 else:
        #                     print(f"   内容: {msg.content}")
                            
    except Exception as e:
        print(f"[错误] {e}")




