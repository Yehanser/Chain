from langgraph.prebuilt import ToolNode

from langgraph.graph import StateGraph,START,END


from langgraph.graph.message import MessagesState

from langgraph.checkpoint.memory import InMemorySaver


from langchain_ollama import ChatOllama

from langchain_core.tools import tool

from pydantic import BaseModel,Field

from langchain_core.prompts import ChatPromptTemplate,MessagesPlaceholder

from langgraph.store.memory import InMemoryStore 


from langgraph.store.base import BaseStore

from langgraph.runtime import Runtime  #节点里面使用
 

from langchain.tools import ToolRuntime  #工具里面使用



class Weather(BaseModel):
    city: str = Field(description="The city to get the weather of")


@tool(args_schema=Weather)
def get_weather(city: str) -> Weather:
    """获取指定城市的天气信息"""
    return f"{city}的天气是晴天"

class UserData(BaseModel):
    user_id: str = Field(description="The id of the user")
    query: str = Field(description="用户询问的问题 应该是与用户爱好或者个人信息相关的问题")

@tool(args_schema=UserData)
def get_uer_data(query: str,tool_runtime: ToolRuntime) -> str:
    "获取用户的个人信息 当用户询问的问题中 或者你执行的过程中需要用户的 爱好 名字"

    namespace = ("memories", user_id)
    user_data = tool_runtime.store.search(namespace, query=query,limit=1).value["data"]
    return user_data


class WriteUserData(BaseModel):
    user_id: str = Field(description="The id of the user")
    key_: str = Field(description="只能写入爱好 名字 不能写入其他信息，爱好 名字 是key_的值")
    value_: str = Field(description="The value of the user data")


@tool(args_schema=WriteUserData)
def write_uer_data(key_: str,value_: str,tool_runtime: ToolRuntime) -> str:
    "写入用户的个人信息 当用户询问的问题中 有用户的 爱好 名字等 "

    if key_ not in ["爱好", "名字"]:
        return "只能写入爱好 名字 不能写入其他信息"


    config = tool_runtime.config["configurable"]

    user_id = tool_runtime.context.user_id

    namespace = ("memories", user_id)
    user_data = tool_runtime.store.put(namespace, key_, {"data": value_})

    return f"写入{key_}成功"

tool_list = [get_weather,get_uer_data,write_uer_data]

#模型绑定工具
llm = ChatOllama(model="qwen3.5:9b", base_url="http://192.168.1.105:11434")
model_with_tools = llm.bind_tools(tool_list)

#节点注入工具
tool_node = ToolNode(tools=tool_list)


from dataclasses import dataclass

@dataclass
class Context:
    user_id: str 


store = InMemoryStore()
namespace = ("memories", "user_1")
store.put(namespace, "rules", {"data": "回答只能使用中文，回答的时候必须讲清楚前因后果"})




from langgraph.config import get_config

from langchain_core.runnables import RunnableConfig

def chatbot(state: MessagesState, runtime: Runtime[Context],config: RunnableConfig):
    top_p = config["configurable"].get("top_p", 0.9)
    store = config.store
    user_id = runtime.context.user_id

    print(user_id)

    rules = store.get(namespace, "rules")
    print(rules.value["data"])

    prompt = ChatPromptTemplate.from_messages([
        ("system", "You are a helpful assistant that can answer questions and help with tasks.{rules}"),
        MessagesPlaceholder(variable_name="messages"),
    ])

    chain = prompt | model_with_tools

    result = chain.invoke({"messages": state["messages"],"rules": rules.value["data"]})

    return {"messages": [result]}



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
graph = builder.compile(checkpointer=checkpointer, store=store)

config = {"configurable": {"thread_id": "user_1","top_p": 0.9}}

res = graph.invoke({"messages": [{"role": "user", "content": "你好，我叫张三，我喜欢编程"}]}, config=config,context=Context(user_id="user_1"))






