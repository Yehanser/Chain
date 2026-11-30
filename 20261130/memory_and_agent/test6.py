
#告诉模型他有什么工具可以使用 以及工具需要的参数 
#模型根据问题的需要 选择工具 以及返回工具所需要的参数
#外部的代码去执行 工具

from langchain_ollama import ChatOllama
from  langchain_core.prompts import ChatPromptTemplate,MessagesPlaceholder

from langchain_core.output_parsers import JsonOutputParser

from langchain_core.messages import AIMessage,HumanMessage,ToolMessage,SystemMessage
model = ChatOllama(model="qwen3.5:9b",base_url="http://192.168.1.105:11434")


def get_weather(city: str) -> str: # 工具函数 返回天气信息
    return f"The weather in {city} is sunny."


def add(a: int, b: int) -> int: # 工具函数 返回两个数的和
    return a + b


prompt = ChatPromptTemplate.from_messages([
    ("system", '''你是一个ai助手，你有以下工具可以使用：{tool}，请根据用户的问题选择合适的工具。
你必须只输出一个 JSON 对象。
需要调用工具时：
{{"tool_name": "get_weather", "parameters": {{"city": "北京"}}}}
不需要工具时：
{{"content_message": "回复用户的内容"}}'''),
    MessagesPlaceholder(variable_name="history"),
    ("human", "{input}"),
    MessagesPlaceholder(variable_name="tool_messages_test"),
])


tools = """
get_weather(city: str) -> str: #  city: 城市名称 工具函数 返回天气信息
add(a: int, b: int) -> int: #  a: 第一个数  b: 第二个数   工具函数 返回两个数的和

例子:{'tool_name': 'get_weather', 'parameters': {'city': '北京'}}

"""


chain = prompt | model | JsonOutputParser()

tool_messages_test = []

history = []

res = chain.invoke({"input": "北京天气怎么样？", "tool": tools, "tool_messages_test": tool_messages_test, "history": history})


print(res)

history.append(HumanMessage(content="北京天气怎么样？"))

history.append(AIMessage(content=str(res)))



if res["tool_name"] == "get_weather":
    print(get_weather(**res["parameters"]))
    tool_messages_test.append(HumanMessage(content=get_weather(**res["parameters"])))
elif res["tool_name"] == "add":
    print(add(**res["parameters"]))
    tool_messages_test.append(HumanMessage(content=add(**res["parameters"])))



res2 = chain.invoke({"input": "请看工具消息并回复用户", "tool": tools, "tool_messages_test": tool_messages_test, "history": history})


print(res2)
