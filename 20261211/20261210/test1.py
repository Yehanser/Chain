# from langchain_community.document_loaders import PyPDFLoader

# ## pip install pymupdf==1.25.5 -i https://pypi.tuna.tsinghua.edu.cn/simple

# pdf_loader = PyPDFLoader("/teacher_data/wtb/教学文档/大模型教学文档/large_model/bigmodel/RAG/car_info.pdf")


# documents = pdf_loader.load()

# print(type(documents))  #list

# print(type(documents[0]))  #Document

# print(documents[0])


from langchain_community.document_loaders import UnstructuredWordDocumentLoader

# pip install unstructured==0.17.2 -i https://pypi.tuna.tsinghua.edu.cn/simple
#可以保留文档结构（标题、段落等）

# #加载文档
# 底层用 unstructured 库
# 能保留文档结构（标题层级、段落分隔等）
# 适合需要结构化信息的 RAG 场景


filepath="/teacher_data/wtb/教学文档/大模型教学文档/large_model/bigmodel/data/峨眉山讲解词.docx"

doc_loader = UnstructuredWordDocumentLoader(file_path=filepath,mode="elements")

documents = doc_loader.load()

print(type(documents))  #list

print(len(documents))


print(type(documents[0]))  #Document
print(documents[0])


#过滤一些东西
SKIP_CATEGORIES = {"Header", "Footer", "PageNumber"}

filtered = [
    doc for doc in documents
    if doc.metadata.get("category") not in SKIP_CATEGORIES
]





'''
模式	粒度	适用场景
single	整个文档	文档较短，需整体处理
elements	段落/标题/列表等元素	需要精细结构化解析，保留语义边界
paged	按页	需要按页面区分内容

使用 elements 模式时，每个 Document 的 metadata 会包含额外信息：
{
    "source": "xxx.docx",
    "category": "Title",        # 元素类型
    "element_id": "abc123",     # 元素唯一ID
    "filename": "xxx.docx",
    "page_number": 1,
    ...
}

category 常见值包括：Title、NarrativeText、ListItem、Table、Header、Footer 等。
需要对category进行过滤
'''




