from langchain_ollama import ChatOllama

from langgraph.graph.message import MessagesState

from langgraph.checkpoint.memory import InMemorySaver

from langchain_core.tools import tool
from pydantic import BaseModel,Field

from langgraph.prebuilt import ToolNode

from langchain_core.prompts import ChatPromptTemplate,MessagesPlaceholder

from langgraph.graph import StateGraph,START,END


model = ChatOllama(model="qwen3.5:9b", base_url="http://192.168.1.105:11434")


class Weather(BaseModel):
    city: str = Field(description="The city to get the weather of")


@tool(args_schema=Weather)
def get_weather(city: str) -> Weather:
    """获取指定城市的天气信息"""
    return f"{city}的天气是晴天"


model_with_tools = model.bind_tools([get_weather])


tool_node = ToolNode(tools=[get_weather])



def chatbot(state: MessagesState):

    prompt = ChatPromptTemplate.from_messages([
            ("system", "你是一个助手，回答用户的问题"),
            MessagesPlaceholder(variable_name="messages"),
    ])

    chain = prompt | model_with_tools

    res = chain.invoke(state["messages"])

    return {"messages": [res]}



def continue_to_tool(state: MessagesState):
    if state["messages"][-1].tool_calls:
        return "tool_node"
    else:
        return END


builder = StateGraph(MessagesState)

builder.add_node("chatbot", chatbot)
builder.add_node("tool_node", tool_node)

builder.add_edge(START, "chatbot")
builder.add_conditional_edges("chatbot", continue_to_tool,["tool_node", END])
builder.add_edge("tool_node", "chatbot")


checkpointer = InMemorySaver()


graph = builder.compile(checkpointer=checkpointer,interrupt_before=["tool_node"])

res = graph.stream({"messages": [{"role": "user", "content": "今天成都的天气怎么样？"}]},
                   config={"configurable": {"thread_id": "user_1"}},
                   stream_mode="updates")


for chunk in res:
    for node,values in chunk.items():
        print(f"node:{node}")
        print(values)
        print("--------------------------------")


state_snapshot = graph.get_state(config={"configurable": {"thread_id": "user_1"}})

print(state_snapshot.values)


print("工具校验")

tool_name = state_snapshot.values["messages"][-1].tool_calls[0]["name"]

if tool_name == "get_weather":

    for chunk in graph.stream(None,config={"configurable": {"thread_id": "user_1"}},stream_mode="updates"):

        for node,values in chunk.items():
            print(f"node:{node}")
            print(values)
            print("--------------------------------")

else:
    print("不需要使用工具，直接回答")










    