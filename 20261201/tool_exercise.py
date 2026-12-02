"""
runbash工具，本地操作常用
"""


from langchain.tools import tool
from pydantic import BaseModel, Field
import os
import subprocess

class BashCommandInput(BaseModel):
    command: str = Field(description="要执行的bash命令")

@tool(args_schema=BashCommandInput)
def run_bash(command: str) -> str:
    dangerous = ["rm -rf /", "sudo", "shutdown", "reboot", "> /dev/"]
    if any(d in command for d in dangerous):
        return "Error: Dangerous command blocked"

    try:
        r = subprocess.run(command, shell=True, cwd=os.getcwd(), capture_output=True, 
                           text=True, errors="replace", timeout=120)

        out = (r.stdout + r.stderr).strip
        
        return out[:50000] if out else "No output"

    except subprocess.TimeoutExpired:  # 捕获超时问题
        return "Error: Command timed out 120s.\n警告：命令超时120秒。"

    except (FileNotFoundError, OSError) as e:
        return f"Error: {e}"