# 大模型的记忆 RunnableWithMessageHistory

from langchain_core.runnables.history import RunnableWithMessageHistory
from langchain_core.chat_history import InMemoryChatMessageHistory
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder

from langchain_ollama import ChatOllama

model = ChatOllama(model="qwen3.5:4b", base_url="http://127.0.0.1:11434")

# prompt里用MessagesPlaceholder放历史信息
prompt = ChatPromptTemplate.from_messages([
    ("system", "你是一个AI助理"),
    MessagesPlaceholder(variable_name="history"),
    ("human", "{input}")
])

chain = model | prompt