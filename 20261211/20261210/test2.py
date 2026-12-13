# 不同类型的文档  需要清洗的内容不同 没有标准的范式

#采用正则表达式 清洗一些内容

import re

from langchain_community.document_loaders import PyPDFLoader


pdf_loader = PyPDFLoader("/teacher_data/wtb/教学文档/大模型教学文档/large_model/bigmodel/RAG/car_info.pdf")

documents = pdf_loader.load()

# print(type(documents))  #list
# print(type(documents[0]))  #Document
# print(documents[:10])


# 2. 清洗文本（在分割前）

#取消大的换行服
def clean_pdf_text(text: str) -> str:
    _SECTION_HEADERS = "提示信息|警告！|注意！|说明！|帮助信息|图标和插图说明"
    """清洗 PDF 提取文本中的排版折行，保留段落/标题结构。"""
    text = text.replace("\r\n", "\n").replace("\r", "\n")

    # 合并汉字之间的排版折行（如 造\n成、版\n本）
    text = re.sub(r"(?<=[\u4e00-\u9fff])\n(?=[\u4e00-\u9fff])", "", text)

    # 合并标点后的折行（如 部位，\n其他）
    text = re.sub(r"(?<=[，。；：！？、）」』])\n(?=[\u4e00-\u9fff])", "", text)

    # 在常见标题词后恢复换行，避免「提示信息警告！」粘在一起
    text = re.sub(rf"({_SECTION_HEADERS})(?=[\u4e00-\u9fff])", r"\1\n", text)

    # 多个空行压成段落分隔
    text = re.sub(r"\n{3,}", "\n\n", text)

    return text.strip()


import jionlp as jio


# #例1
# text = "请拨打电话13800138000，或400-123-4567"

# jio.clean_text(text)           # 一键清洗：HTML、URL、邮箱、电话、异常字符
# jio.remove_phone_number(text)  # 只删电话
# jio.remove_email(text)         # 只删邮箱
# jio.remove_url(text)           # 只删 URL
# jio.split_sentence(text)       # 中文分句（做 chunk 很有用）

# print(jio.clean_text(text))



from langchain_core.documents import Document

clead_documents = []

for doc in documents:
    cleaned_content = clean_pdf_text(jio.clean_text(doc.page_content))

    cleaned_doc = Document(
        page_content=cleaned_content,
        metadata=doc.metadata
    )
    clead_documents.append(cleaned_doc)



print(clead_documents[:1])




