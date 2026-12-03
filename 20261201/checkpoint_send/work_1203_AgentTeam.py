from langchain_ollama import ChatOllama
from langchain_core.tools import tool
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import StateGraph, START, END
from typing import TypedDict, Annotated
from langgraph.graph.message import add_messages

# ================= 1. 工具定义 =================
@tool
def get_weather(city: str) -> str:
    """获取城市天气"""
    return f"{city}天气晴朗，25度"

@tool
def add(a: int, b: int) -> int:
    """计算两个数字相加"""
    return a + b

# ================= 2. 共享模型 =================
# 确保你的 Ollama 正在运行
model = ChatOllama(model="qwen3.5:4b", base_url="http://127.0.0.1:11434")

# ================= 3. 状态定义 =================
class TeamState(TypedDict):
    messages: Annotated[list, add_messages]
    next: str  # 主管用来记录下一步该谁出场

# ================= 4. 节点定义 =================
def supervisor_node(state: TeamState):
    """👑 主管：负责路由"""
    system_prompt = """你是一个团队主管。你的团队有：
    - weather_worker（负责查天气）
    - math_worker（负责做数学计算）
    
    请分析用户的最新请求：
    如果需要查天气，只输出：weather_worker
    如果需要算数学，只输出：math_worker
    如果任务已完成，或者不需要工具，只输出：FINISH
    请只输出上述三个词之一，不要加任何标点或解释。"""
    
    response = model.invoke([SystemMessage(content=system_prompt)] + state["messages"])
    decision = response.content.strip()
    
    # 容错处理：防止 4b 小模型输出废话（比如 "weather_worker."）
    if "weather" in decision.lower():
        next_step = "weather_worker"
    elif "math" in decision.lower():
        next_step = "math_worker"
    else:
        next_step = "FINISH"
        
    print(f"👔 [主管] 决定路由至: {next_step}")
    return {"next": next_step}


def weather_worker_node(state: TeamState):
    """🌤️ 天气工人"""
    print("🌤️ [天气专家] 开始工作...")
    model_with_tool = model.bind_tools([get_weather])
    response = model_with_tool.invoke(
        [SystemMessage(content="你是天气专家，请调用工具查询天气。")] + state["messages"]
    )
    
    outputs = [response]
    # 如果模型生成了工具调用，工人自己执行工具
    if response.tool_calls:
        for tc in response.tool_calls:
            result = get_weather.invoke(tc["args"])
            outputs.append(ToolMessage(content=str(result), tool_call_id=tc["id"]))
            
    return {"messages": outputs}


def math_worker_node(state: TeamState):
    """🧮 数学工人"""
    print("🧮 [数学专家] 开始工作...")
    model_with_tool = model.bind_tools([add])
    response = model_with_tool.invoke(
        [SystemMessage(content="你是数学专家，请调用工具进行计算。")] + state["messages"]
    )
    
    outputs = [response]
    if response.tool_calls:
        for tc in response.tool_calls:
            result = add.invoke(tc["args"])
            outputs.append(ToolMessage(content=str(result), tool_call_id=tc["id"]))
            
    return {"messages": outputs}

# ================= 5. 组装图 =================
builder = StateGraph(TeamState)

builder.add_node("supervisor", supervisor_node)
builder.add_node("weather_worker", weather_worker_node)
builder.add_node("math_worker", math_worker_node)

builder.add_edge(START, "supervisor")

# 主管路由分发
builder.add_conditional_edges(
    "supervisor",
    lambda state: state["next"],
    {
        "weather_worker": "weather_worker",
        "math_worker": "math_worker",
        "FINISH": END
    }
)

# 工人干完活，必须回主管复命
builder.add_edge("weather_worker", "supervisor")
builder.add_edge("math_worker", "supervisor")

graph = builder.compile()

# ================= 6. 测试运行 =================
if __name__ == "__main__":
    print("--- 主从 Agent 团队已启动 (输入 exit 退出) ---")
    while True:
        user_input = input("\n你: ")
        if user_input.lower() in ["exit", "quit", "退出"]:
            break
            
        result = graph.invoke({"messages": [HumanMessage(content=user_input)]})
        # 打印最终答案
        print(f"AI: {result['messages'][-1].content}")