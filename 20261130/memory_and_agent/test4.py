#大模型的记忆 RunnableWithMessageHistory

from langchain_core.runnables.history import RunnableWithMessageHistory


from langchain_core.chat_history import InMemoryChatMessageHistory  

from langchain_community.chat_message_histories import SQLChatMessageHistory


from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder

from langchain_ollama import ChatOllama

model = ChatOllama(model="qwen3.5:9b",base_url="http://192.168.1.105:11434")




#2. prompt 里用 MessagesPlaceholder 放历史消息

prompt = ChatPromptTemplate.from_messages([
    ("system", "你是一个有帮助的AI助手。"),
    MessagesPlaceholder(variable_name="history"),
    ("human", "{input}"),
])


chain = prompt | model


def get_session_history(session_id: str):
    return SQLChatMessageHistory(
            session_id=session_id,  # 会话 ID（必须，提供唯一标识）
            connection="mysql+pymysql://root:da123456@192.168.2.197:13307/48",  # SQL 连接引擎（替换了 url，支持 MySQL 等） 
        )




chain_with_history = RunnableWithMessageHistory(
    chain,
    get_session_history,
    input_messages_key="input",
    history_messages_key="history",
)



res = chain_with_history.invoke({"input": "我叫张三"}, config={"configurable": {"session_id": "user-001"}})

print(res.content)


res2 = chain_with_history.invoke({"input": "我叫什么？"}, config={"configurable": {"session_id": "user-002"}})

print(res2.content)
