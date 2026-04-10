"""
config_skills.py —— Skill 工具集配置

Skills 是主 Agent 可直接调用的原子工具，每个 skill 用 @tool 装饰。
新增 skill：在此文件定义后，加入 SKILLS 列表即可自动挂载到 Agent。
"""

import os
from datetime import datetime, timedelta, timezone

from langchain_core.tools import tool


@tool
def calculator(expression: str) -> str:
    """
    计算数学表达式，返回结果字符串。
    示例输入：'2 ** 10 + 100 / 4'
    """
    try:
        allowed = {k: v for k, v in __builtins__.items() if k in ("abs", "round", "min", "max", "sum", "pow")} if isinstance(__builtins__, dict) else {}
        result = eval(expression, {"__builtins__": allowed})  # noqa: S307
        return str(result)
    except Exception as e:
        return f"计算错误：{e}"


@tool
def get_current_time() -> str:
    """返回当前北京时间，格式：YYYY-MM-DD HH:MM:SS。"""
    tz = timezone(timedelta(hours=8))
    return datetime.now(tz).strftime("%Y-%m-%d %H:%M:%S")


@tool
def text_length(text: str) -> str:
    """统计文本的字符数和词数（按空格分词）。"""
    chars = len(text)
    words = len(text.split())
    return f"字符数：{chars}，词数（空格分词）：{words}"


@tool
def format_json(data: str) -> str:
    """
    格式化 JSON 字符串，使其更易读。
    输入：合法的 JSON 字符串。
    """
    import json
    try:
        parsed = json.loads(data)
        return json.dumps(parsed, ensure_ascii=False, indent=2)
    except Exception as e:
        return f"JSON 解析失败：{e}"


@tool
def read_file(path: str) -> str:
    """
    读取指定路径的文本文件内容（支持代码、txt、md 等）。
    输入：文件的绝对路径或相对路径。
    """
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return f"文件不存在：{path}"
    except Exception as e:
        return f"读取失败：{e}"


@tool
def write_file(path: str, content: str) -> str:
    """
    将内容写入指定路径的文件（不存在则创建，存在则覆盖）。
    输入：
        path    — 文件路径（绝对或相对）
        content — 要写入的文本内容
    """
    try:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        return f"已写入：{path}（{len(content)} 字符）"
    except Exception as e:
        return f"写入失败：{e}"


# 挂载到主 Agent 的 skill 列表，新增 skill 在此追加
SKILLS: list = [
    calculator,
    get_current_time,
    text_length,
    format_json
]
