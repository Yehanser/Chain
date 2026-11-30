# 自定义输出解释器的key
from langchain_core.output_parsers import PydanticOutputParser
from pydantic import BaseModel, Field   # 用于数据验证和解析的库
from langchain_core.prompts import PromptTemplate
from langchain_ollama import ChatOllama
from langchain_core.prompts import PromptTemplate
from langchain_core.output_parsers import JsonOutputParser

class BookInfo(BaseModel):
    book_name: str = Field(description="书籍的名字")
    author_name: str = Field(description="书籍的作者")

model = ChatOllama(model="qwen3.5:4b", base_url="http://127.0.0.1:11434")

output_parser = PydanticOutputParser()[BookInfo](pydantic_object=BookInfo)

prompt = PromptTemplate(
    template="你是一个助手，请根据用户的问题来提取书籍的名字和作者，输出格式为{format_instructions}，问题是{question}。",
    input_variables=["format_instructions", "question"],
    )

chain = prompt | model | output_parser

res = chain.invoke({"question": "成都今天25摄氏度，在下雨", "format_instructions": in_format_instructions})
print(res)
print(type(res))