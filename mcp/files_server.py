"""
板块 1：文件工具
让 AI 能"看见"项目里的代码和文档。

只做三件最常用的事：
  1. list_files        看看文件夹里有什么
  2. read_file         读某个文件的内容（带行号）
  3. search_in_project 在项目里搜一段文字

运行：python mcp/files_server.py

沙箱根目录由环境变量 MCP_FILES_ROOT 决定（默认是仓库根目录）。
这样同一份代码在宿主机和容器里都能跑，不再依赖某个人的绝对路径。
"""

import os
from pathlib import Path

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("文件助手")

# 只允许访问这个根目录里面的东西。
# 容器里 MCP_FILES_ROOT=/app；本机默认是仓库根目录。
ROOT = Path(os.getenv("MCP_FILES_ROOT") or Path(__file__).resolve().parent.parent).resolve()

# 这些文件夹是缓存/垃圾场，搜索时直接跳过，不然又慢又没用
SKIP_FOLDERS = {".git", ".venv", "venv", "__pycache__", ".idea", "node_modules", "node_models"
                , "env", "dist", "build", "pytest_cache", "vscode"}

# 只搜这些结尾的文本文件，图片、压缩包之类的搜了也没意义
TEXT_SUFFIXES = {".py", ".txt", ".md", ".json", ".toml", ".yaml", ".yml",
                 ".csv", ".html", ".css", ".js", ".sql", ".log", ".ini"}


def safe_path(raw: str) -> Path:
    """
    把用户给的路径，变成真实的绝对路径，并检查它有没有跑出 ROOT 之外。

    比如用户传 "../../Windows/System32"，拼出来后会跑到 ROOT 外面，
    这里就直接报错，不让他读。
    """
    target = (ROOT / raw).resolve()
    if not target.is_relative_to(ROOT):
        raise ValueError(f"只能访问 {ROOT} 里面的文件，拒绝了：{raw}")
    return target


@mcp.tool()
def list_files(path: str = ".") -> str:
    """列出文件夹里有哪些文件和子文件夹。

    参数:
    - path: 相对路径，"." 表示当前目录，也可以传 "src" 这种子文件夹名
    """
    folder = safe_path(path)
    if not folder.is_dir():
        return f"{path} 不是一个文件夹"

    lines = []
    for item in sorted(folder.iterdir()):
        if item.is_dir():
            lines.append(f"[文件夹] {item.name}/")
        else:
            lines.append(f"{item.name}    {item.stat().st_size} 字节")

    return "\n".join(lines) if lines else "（空文件夹）"


@mcp.tool()
def read_file(path: str, start_line: int = 1, max_lines: int = 200) -> str:
    """读取一个文本文件，返回带行号的内容。

    参数:
    - path: 文件路径，比如 "mcp_test.py"
    - start_line: 从第几行开始读，默认第 1 行
    - max_lines: 最多读多少行，默认 200 行（防止一次塞太多内容给 AI）
    """
    file = safe_path(path)
    if not file.is_file():
        return f"找不到文件：{path}"

    text = file.read_text(encoding="utf-8", errors="ignore")
    all_lines = text.splitlines()

    begin = start_line - 1
    end = begin + max_lines
    picked = all_lines[begin:end]

    # 每行前面加行号，AI 引用代码时就能说"第 12 行"
    result = "\n".join(f"{begin + i + 1:>4}| {line}" for i, line in enumerate(picked))

    if end < len(all_lines):
        result += f"\n…… 文件一共 {len(all_lines)} 行，后面还剩 {len(all_lines) - end} 行"

    return result


@mcp.tool()
def search_in_project(keyword: str, path: str = ".") -> str:
    """在整个项目里搜索包含某段文字的文件，返回"文件:行号: 内容"。

    适合回答"这个函数在哪里定义的""哪个文件写了 8080 端口"这类问题。
    比一个一个读文件快得多：只把命中的那几行交给 AI。

    参数:
    - keyword: 要搜的文字，区分大小写
    - path: 从哪个文件夹开始搜，默认整个项目
    """
    start = safe_path(path)
    results = []

    for file in start.rglob("*"):
        # 第一层过滤：必须是文件，且不在垃圾文件夹里
        if not file.is_file():
            continue
        if any(folder in SKIP_FOLDERS for folder in file.parts):
            continue
        # 第二层过滤：只看文本文件
        if file.suffix.lower() not in TEXT_SUFFIXES:
            continue

        content = file.read_text(encoding="utf-8", errors="ignore")
        for number, line in enumerate(content.splitlines(), 1):
            if keyword in line:
                results.append(f"{file.relative_to(ROOT)}:{number}: {line.strip()}")
                if len(results) >= 50:
                    return "\n".join(results) + "\n…… 命中太多，只显示前 50 条"

    if not results:
        return f"没有找到包含「{keyword}」的内容"
    return "\n".join(results)


if __name__ == "__main__":
    mcp.run()
