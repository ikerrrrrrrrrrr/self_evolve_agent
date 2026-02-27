"""联网调研：web_research；可选 DuckDuckGoSearchRun 备用。易失败时兜底返回简短错误。"""
from langchain_core.tools import tool

from agent.tools.common import with_retry
from agent.web_research import run_web_research as _run_web_research


@tool
@with_retry(max_attempts=2, tool_name="web_research")
def web_research(query: str) -> str:
    """联网调研：先 DuckDuckGo 搜索，再抓取前几条链接的正文并返回。用于查天气、新闻、实时信息、如何做某事等，请优先用本工具而非 run_cmd(curl)。"""
    return _run_web_research(query)


def _web_search_fallback():
    try:
        from langchain_community.tools import DuckDuckGoSearchRun
        return DuckDuckGoSearchRun()
    except Exception:
        return None


def get_web_tools():
    """返回 web 相关工具列表（含可选备用）。"""
    out = [web_research]
    fallback = _web_search_fallback()
    if fallback is not None:
        out.append(fallback)
    return out


TOOLS = [web_research]
