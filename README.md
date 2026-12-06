# 软件安装

UV

powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"

docker desktop

CC Switch



# 虚拟环境

uv python install 3.12

uv python list



**手动创建项目文件夹后进入cmd拉取python解释器：**

uv init . -p 3.12

创建环境

uv venv

下载插件包体

uv pip install ...

更新pyproject

uv add ...

查看环境安装的插件包体

uv pip list



ollama run qwen3.5:4b



uv pip install langchain
uv pip install openai
uv pip install ollama
uv pip install langchain-ollama
uv pip install langchain-openai

uv add langchain openai ollama langchain-ollama langchain-openai fastapi uvicorn httpx langchain_community langgraph pymysql langgraph-checkpoint-redis langgraph-checkpoint-mysql



