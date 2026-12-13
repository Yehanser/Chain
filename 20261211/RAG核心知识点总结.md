# RAG 核心知识点总结

## 0. 一页速览

```mermaid
flowchart LR
    subgraph OFF["离线：建库"]
        A["原始文档<br/>PDF / Word"] --> B["文档加载<br/>Loader"]
        B --> C["数据清洗<br/>jionlp + 正则"]
        C --> D["文本分割<br/>chunk"]
        D --> E["Embedding<br/>qwen3-embedding"]
        E --> F[("Milvus<br/>向量数据库")]
    end
    subgraph ON["在线：问答"]
        Q["用户问题"] --> QE["问题向量化"]
        QE --> R["检索 Top-K<br/>as_retriever"]
        F -.-> R
        R --> T["检索工具<br/>create_retriever_tool"]
        T --> L["Agent + LLM<br/>生成答案"]
    end
```

| 环节 | 课上做法 | 章节 |
|---|---|---|
| 加载 | PyPDFLoader / PyMuPDFLoader / UnstructuredWordDocumentLoader | §4 |
| 清洗 | 正则 `clean_pdf_text` + `jio.clean_text` | §5 |
| 分割 | RecursiveCharacterTextSplitter | §6 |
| 向量化 | OllamaEmbeddings（qwen3-embedding:0.6b） | §7 |
| 存储 | Milvus | §8 |
| 检索 | as_retriever、BM25、混合检索写入 | §9 |
| 生成 | create_retriever_tool + create_agent | §10 |
| 串起来 | 一条完整流程 | §11 |

---

## 1. RAG 是什么、为什么需要它

**定义**：RAG（Retrieval-Augmented Generation，检索增强生成）由 Facebook AI Research（FAIR）于 2020 年提出。它把传统信息检索系统（数据库）的优势与生成式大语言模型（LLM）的能力结合起来：先从外部知识库检索相关信息，再把它作为提示（Prompt）的一部分交给 LLM，从而增强模型处理知识密集型任务（问答、摘要、内容生成）的能力。

| 问题 | 表现 | RAG 的解法 |
|---|---|---|
| **知识截止** | 每个基础模型都有知识截止，训练之后的事一概不知 | 知识放在外部库，随时增删改，不重训模型 |
| **幻觉** | 模型会自信地编造错误答案 | 答案要有检索到的原文作依据，可溯源 |
| **数据安全** | 敏感信息有泄露风险 | 私有数据留在自己的向量库，只把命中的片段送进 Prompt |

---

## 2. 检索、增强、生成

- **检索**：从预先建好的知识库中，找出与问题相关的信息（chunk）。目的是给生成过程提供上下文与知识支撑。
- **增强**：把检索到的信息作为上下文**塞进 Prompt**，增强模型对特定问题的理解与回答能力。
- **生成**：LLM 拿着"被增强过的 Prompt"生成最终答案。

---

## 3. 完整工作流

**离线（建库，一次或增量）**

1. 收集数据：文档、网页、数据库
2. 数据清洗：去噪、去重、去掉无关信息
3. 文本分割：切成 chunk
4. 向量化：Embedding 模型把 chunk 转成向量
5. 入库：向量 + 原文 + metadata 一起存进向量数据库

**在线（每次提问）**

6. 问题向量化：**必须用与建库相同的 Embedding 模型**
7. 相似度检索 + 排序：取 Top-K 个 chunk
8. 上下文融合 → 拼 Prompt → LLM 生成答案

```text
RAG = 检索（找对料） + 增强（喂对料） + 生成（说对话）
```

---

## 4. 环节一：文档加载（Document Loader）

加载器统一返回 `Document` 对象，两个核心属性：

| 属性 | 含义 |
|---|---|
| `page_content` | 文档正文（字符串） |
| `metadata` | 描述性数据：`source`、`page`、`category` 等 |

### 4.1 PDF：PyPDFLoader / PyMuPDFLoader

两个加载器 API 一样，都是**一页返回一个 Document**。

```python
from langchain_community.document_loaders import PyMuPDFLoader

pdf_loader = PyMuPDFLoader("./data/car_info.pdf")
documents = pdf_loader.load()          # list[Document]，一页一个

print(type(documents), len(documents)) # <class 'list'> 354
print(documents[0].metadata)           # source / page / total_pages ...
```

### 4.2 Word：UnstructuredWordDocumentLoader

能保留文档结构（标题层级、段落分隔），适合需要结构化信息的 RAG 场景。`mode` 决定切分粒度：

| mode | 粒度 | 适用场景 |
|---|---|---|
| `single` | 整个文档一个 Document | 文档较短，需整体处理 |
| `elements` | 段落 / 标题 / 列表等元素 | 需要精细结构化解析，保留语义边界 |
| `paged` | 按页 | 需要按页面区分内容 |

```python
from langchain_community.document_loaders import UnstructuredWordDocumentLoader

doc_loader = UnstructuredWordDocumentLoader(
    file_path="./data/峨眉山讲解词.docx",
    mode="elements",        # 课上第一天用 elements，第二天也用过 paged
)
documents = doc_loader.load()
```

`elements` 模式会在 metadata 里多出 `category`（元素类型）、`element_id`（元素唯一 ID）、`page_number` 等字段：

```json
{
  "source": "xxx.docx",
  "category": "Title",
  "element_id": "abc123",
  "filename": "xxx.docx",
  "page_number": 1
}
```

`category` 常见取值：`Title`、`NarrativeText`、`ListItem`、`Table`、`Header`、`Footer`、`PageNumber`。**需要对 category 进行过滤**，只过滤明确无用的类型：

```python
# UncategorizedText 要保留，别误杀
SKIP_CATEGORIES = {"Header", "Footer", "PageNumber"}

filtered = [
    doc for doc in documents
    if doc.metadata.get("category") not in SKIP_CATEGORIES
]
```

---

## 5. 环节二：数据清洗（Clean）

不同类型的文档需要清洗的内容不同，**没有标准的范式**。用了正则 + jionlp。

### 5.1 正则清洗（处理 PDF 折行）

PDF 抽取最常见的问题是"一句话被硬换行切断"，检索时语义就碎了。核心是**合并汉字之间的换行，但保留真正的段落边界**。

```python
import re

def clean_pdf_text(text: str) -> str:
    _SECTION_HEADERS = "提示信息|警告！|注意！|说明！|帮助信息|图标和插图说明"
    text = text.replace("\r\n", "\n").replace("\r", "\n")

    # 1) 合并汉字之间的排版折行：造\n成 → 造成
    text = re.sub(r"(?<=[\u4e00-\u9fff])\n(?=[\u4e00-\u9fff])", "", text)
    # 2) 合并中文标点后的折行：部位，\n其他 → 部位，其他
    text = re.sub(r"(?<=[，。；：！？、）」』])\n(?=[\u4e00-\u9fff])", "", text)
    # 3) 在常见标题词后补回换行，避免「提示信息警告！」粘成一团
    text = re.sub(rf"({_SECTION_HEADERS})(?=[\u4e00-\u9fff])", r"\1\n", text)
    # 4) 多个空行压成段落分隔
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()
```

### 5.2 jionlp 一键清洗

```python
import jionlp as jio

text = "请拨打电话13800138000，或400-123-4567"
jio.clean_text(text)           # 一键清洗：HTML、URL、邮箱、电话、异常字符
jio.remove_phone_number(text)  # 只删电话
jio.remove_email(text)         # 只删邮箱
jio.remove_url(text)           # 只删 URL
jio.split_sentence(text)       # 中文分句（切 chunk 时很有用）
```

### 5.3 两步组合

先用 `jio.clean_text` 去掉噪声，再用正则收拾折行，然后重建 Document 保留原 metadata：

```python
from langchain_core.documents import Document

cleaned_documents = []
for doc in documents:
    cleaned_content = clean_pdf_text(jio.clean_text(doc.page_content))
    cleaned_documents.append(Document(
        page_content=cleaned_content,
        metadata=doc.metadata,
    ))
```

---

## 6. 环节三：文本分割（Chunking）

**为什么必须切**：文档长度往往超过模型上下文；而检索的基本单位是 chunk——每次检索回 K 个 chunk 作为模型可参考的知识。

分割器由两个参数控制：

- `chunk_size`：每块包含的字符数
- `chunk_overlap`：相邻两块共享的字符数，保持上下文连贯、避免切断语义

**通用缺陷：**

1. 粒度太大 → 检索不精准（一块里混了多个主题）
2. 粒度太小 → 信息不全面；答案还可能跨越两个片段

```python
from langchain_text_splitters import RecursiveCharacterTextSplitter

text_splitter = RecursiveCharacterTextSplitter(
    # 分隔符按优先级从高到低：段落 → 行 → 句末标点 → 空格 → 字符（兜底）
    separators=["\n\n", "\n", "(?<=\。！？ )", " ", ""],
    # 每块最大长度
    chunk_size=500,
    # 相邻块重叠，一般取 chunk_size 的 10% ~ 15%
    chunk_overlap=75,
    # 长度计算函数
    length_function=len,
)
chunks = text_splitter.split_documents(cleaned_documents)
```

**参数要点**

| 参数 | 说明 |
|---|---|
| `separators` | 按优先级依次尝试切：段落 → 行 → 句末标点 → 空格 → 字符 |
| `chunk_size` | 每块最大长度，课上用 500 |
| `chunk_overlap` | 相邻块重叠，课上用 75（约为 `chunk_size` 的 15%） |
| `length_function` | 默认 `len`，按字符数计长 |

> 课上 `separators` 里写了正则 `(?<=\。！？ )`，但没传 `is_separator_regex=True`。默认按普通字符串处理，这条正则不会生效——要么补上这个参数，要么把分隔符换成普通的 `。！？`。

---

## 7. 环节四：Embedding

用 Ollama 部署的 embedding 模型把文本转成向量：

```python
from langchain_ollama import OllamaEmbeddings

embeddings = OllamaEmbeddings(
    model="qwen3-embedding:0.6b",
    base_url="http://192.168.1.105:11434",
)

# 批量把文本转成向量
vectors = embeddings.embed_documents([chunks[0].page_content])
print(len(vectors), len(vectors[0]))    # 1 条文本，1 个向量
```

要点：**建库和查询必须是同一个 embedding 模型**。检索时 `as_retriever` 内部会用同一个模型把问题向量化，模型换了向量就不在同一个语义空间，检索结果等于随机。

---

## 8. 环节五：向量数据库 Milvus

向量数据库专门用来存储和查询向量

### 8.1 连接

```python
from pymilvus import MilvusClient

client = MilvusClient(uri="http://192.168.2.197:19530")
print(client.get_server_version())
client.close()
```

### 8.2 建库写入：Milvus.from_documents

```python
from langchain_milvus import Milvus

vector = Milvus.from_documents(
    documents=chunks,
    embedding=embeddings,
    connection_args={"uri": "http://192.168.2.197:19530"},
    collection_name="travel_knowledge_base",
    enable_dynamic_field=True,      # 允许原样存入自定义 metadata
)
```

### 8.3 连接已有集合（不重新写入）

```python
vector = Milvus(
    embedding_function=embeddings,
    connection_args={"uri": "http://192.168.2.197:19530"},
    collection_name="travel_knowledge_base",
)
```

> `collection_name` 要记住：写入和查询必须是同一个集合、同一个 `uri`。

---

## 9. 环节六：检索

### 9.1 向量检索：as_retriever

```python
retriever = vector.as_retriever(search_kwargs={"k": 2})

docs = retriever.invoke("峨眉山有哪些景点？")
print(docs[0].page_content)
```

### 9.2 两种检索思路

| 方式 | 原理 | 擅长 |
|---|---|---|
| **稠密检索**（向量） | 把问题和文档都变成向量，算相似度 | 语义相近、换了说法也能召回 |
| **稀疏检索**（BM25） | 按词频、词的稀有度打分 | 关键词、型号、专有名词精确命中 |

所以后面会有 BM25，以及把两种向量一起写进 Milvus 的混合检索。

### 9.3 BM25：中文必须接分词器

```python
import jieba
from langchain_community.retrievers import BM25Retriever

# 中文分词函数，过滤空白词
def chinese_tokenizer(text: str):
    return [word for word in jieba.cut(text) if word.strip()]

bm25_retriever = BM25Retriever.from_documents(
    chunks,
    preprocess_func=chinese_tokenizer,   # 不传分词器，整句会被当成一个 token
)

print(bm25_retriever.invoke("汽车车顶行李架最大载荷是多少？"))
```

### 9.4 混合检索：把 dense 和 sparse 一起写进 Milvus

用 Milvus 内置的 BM25，同时写入稠密向量和稀疏向量：

```python
from langchain_milvus import Milvus, BM25BuiltInFunction

vectorstore = Milvus.from_documents(
    documents=chunks,
    embedding=embeddings,
    builtin_function=BM25BuiltInFunction(
        analyzer_params={"type": "chinese"}     # 中文分析器，省掉手动分词
    ),
    vector_field=["dense", "sparse"],           # 一个集合存两种向量
    connection_args={"uri": "http://192.168.1.105:19530"},
    collection_name="car_info",
    drop_old=False,                             # 追加写入，不破坏已有数据
)
```

> 这段是另一个 demo：`car_info` 集合建在 `192.168.1.105` 上，和上面的 `travel_knowledge_base` 互不相干，各用各的库。

---

## 10. 环节七：检索工具与 Agent

### 10.1 检索器 → 工具

```python
from langchain_core.tools.retriever import create_retriever_tool

retriever_tool = create_retriever_tool(
    retriever,
    name="travel_knowledge_base",
    description="当你搜索旅游相关的知识的时候你就可以调用该工具查询旅游知识库",
)
```

`description` 决定了 Agent 什么时候调用这个工具，要写清楚用途。

### 10.2 组装 Agent

课上用 DeepSeek 的 OpenAI 兼容接口，key 放在 `.env` 里：

```python
import os
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from langchain.agents import create_agent

load_dotenv(".env")

llm = ChatOpenAI(
    model="deepseek-flash",
    api_key=os.getenv("API_KEY"),
    base_url="https://api.deepseek.com",
)

agent = create_agent(tools=[retriever_tool], model=llm)

res = agent.invoke({"messages": [("user", "峨眉山有哪些景点？")]})
print(res)
```

Agent 会自己判断要不要调用检索工具；`invoke` 返回的是完整的消息列表。

---

## 11. 把流程串起来

一条最小可运行的链路，全部用课上的写法：

```python
import os
import jionlp as jio
from dotenv import load_dotenv
from langchain_community.document_loaders import UnstructuredWordDocumentLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_core.documents import Document
from langchain_ollama import OllamaEmbeddings
from langchain_milvus import Milvus
from langchain_openai import ChatOpenAI
from langchain_core.tools.retriever import create_retriever_tool
from langchain.agents import create_agent

MILVUS_URI = "http://192.168.2.197:19530"
OLLAMA_URL = "http://192.168.1.105:11434"

# 1) 加载 + 清洗
documents = UnstructuredWordDocumentLoader(
    "./data/峨眉山讲解词.docx", mode="paged"
).load()

cleaned_documents = [
    Document(page_content=jio.clean_text(d.page_content), metadata=d.metadata)
    for d in documents
]

# 2) 分割
chunks = RecursiveCharacterTextSplitter(
    separators=["\n\n", "\n", "(?<=\。！？ )", " ", ""],
    chunk_size=500,
    chunk_overlap=75,
    length_function=len,
).split_documents(cleaned_documents)

# 3) 向量化 + 入库
embeddings = OllamaEmbeddings(model="qwen3-embedding:0.6b", base_url=OLLAMA_URL)
Milvus.from_documents(
    documents=chunks,
    embedding=embeddings,
    connection_args={"uri": MILVUS_URI},
    collection_name="travel_knowledge_base",
    enable_dynamic_field=True,
)

# 4) 连接已有集合 + 检索
vector = Milvus(
    embedding_function=embeddings,
    connection_args={"uri": MILVUS_URI},
    collection_name="travel_knowledge_base",
)
retriever = vector.as_retriever(search_kwargs={"k": 2})

# 5) 检索工具 + Agent
load_dotenv(".env")
llm = ChatOpenAI(
    model="deepseek-flash",
    api_key=os.getenv("API_KEY"),
    base_url="https://api.deepseek.com",
)
retriever_tool = create_retriever_tool(
    retriever,
    name="travel_knowledge_base",
    description="当你搜索旅游相关的知识的时候你就可以调用该工具查询旅游知识库",
)
agent = create_agent(tools=[retriever_tool], model=llm)

print(agent.invoke({"messages": [("user", "峨眉山有哪些景点？")]}))
```

---

## 12. 参数速查

| 参数 | 位置 | 课上取值 | 说明 |
|---|---|---|---|
| `chunk_size` | Splitter | 500 | 每块最大字符数 |
| `chunk_overlap` | Splitter | 75 | 约 `chunk_size` 的 15%，防止切断语义 |
| `separators` | Splitter | `["\n\n", "\n", "(?<=\。！？ )", " ", ""]` | 按优先级递归切 |
| `length_function` | Splitter | `len` | 按字符数计长 |
| `mode` | Word 加载 | `elements` / `paged` | elements 按结构元素，paged 按页 |
| `SKIP_CATEGORIES` | Word 过滤 | Header/Footer/PageNumber | 这些类型的元素直接丢掉 |
| `k` | `as_retriever` | 2（可调 3） | 返回的 chunk 数 |
| `model` | Embedding | `qwen3-embedding:0.6b` | 建库与查询必须同一个 |
| `enable_dynamic_field` | Milvus | `True` | 允许存入自定义 metadata |
| `analyzer_params` | BM25BuiltInFunction | `{"type": "chinese"}` | 中文分词 |
| `drop_old` | Milvus | `False` | 追加写入，不动已有数据 |

---

## 13. 踩坑清单

1. **建库与查询的 embedding 模型不一致** → 向量空间不同，检索结果接近随机。换模型必须重建库。
2. **中文 BM25 不接分词器** → 整句被当成一个 token，召回基本失效。用 `jieba` 或 Milvus 的 `analyzer_params={"type": "chinese"}`。
3. **`separators` 里的正则默认不生效** → 需要 `is_separator_regex=True`；课上没传，`(?<=\。！？ )` 被当成了普通字符串。
4. **`collection_name` / `uri` 写错或对不上** → 返回空结果而不是报错，很难发现。写入和查询要对齐。
5. **`API_KEY` 别硬编码** → 放进 `.env`，`load_dotenv` 之后再 `os.getenv`。
6. **清洗顺序** → 课上先 `jio.clean_text` 去噪声，再用正则合并折行；反过来折行合并不干净。

---

## 14. 一页速记

```text
RAG = 检索 + 增强 + 生成
      检索到的 chunk 增强 Prompt，LLM 生成答案（主语别搞反）

离线：加载 → 清洗 → 切分 → Embedding → Milvus
在线：问题 → as_retriever Top-K → 转成检索工具 → Agent / LLM 生成

课上参数：chunk_size=500、chunk_overlap=75（15%）、k=2
          qwen3-embedding:0.6b、BM25 用 jieba 分词

一句话：RAG 就是开卷考试——先翻书，再回答问题。
```
