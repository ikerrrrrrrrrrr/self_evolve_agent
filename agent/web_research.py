"""
联网调研：DuckDuckGo 搜索 + 抓取前 N 条 URL 正文（借鉴 ai_searcher 思路）。
供 agent 查天气、新闻、实时信息时使用，替代 run_cmd(curl)。
"""
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from agent.config import get_workspace

WORKSPACE = get_workspace()
MAX_SEARCH_RESULTS = 8
MAX_FETCH_URLS = 3
FETCH_TIMEOUT = 12
FETCH_RETRIES = 1
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; rv:109.0) Gecko/20100101 Firefox/115.0"
MAX_TEXT_PER_PAGE = 4000


def _extract_main_text(html: str) -> str:
    """从 HTML 抽主文，无 trafilatura 时用正则去标签。"""
    if not html or html.strip().startswith("[抓取失败"):
        return html or ""
    try:
        import trafilatura
        out = trafilatura.extract(html, include_comments=False, include_tables=True)
        if out and len(out.strip()) > 100:
            return out.strip()
    except Exception:
        pass
    # fallback: 去 script/style 再去所有标签
    s = re.sub(r"<script[^>]*>[\s\S]*?</script>", " ", html, flags=re.I)
    s = re.sub(r"<style[^>]*>[\s\S]*?</style>", " ", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _fetch_one(url: str) -> tuple[str, str]:
    """抓取单 URL，返回 (url, raw_html 或 错误信息)。"""
    if not url or not url.strip().startswith("http"):
        return url, ""
    url = url.strip()
    last_err = None
    delay = 1.0
    for attempt in range(FETCH_RETRIES + 1):
        try:
            import urllib.request
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=FETCH_TIMEOUT) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return url, raw
        except Exception as e:
            last_err = e
            if attempt < FETCH_RETRIES:
                time.sleep(delay)
                delay *= 2
    return url, f"[抓取失败: {last_err}]"


def run_web_research(query: str, max_fetch: int = MAX_FETCH_URLS) -> str:
    """
    对 query 做 DuckDuckGo 搜索，再抓取前 max_fetch 条 URL 的正文并拼接返回。
    返回格式：根据搜索与抓取：\n\n[1] title\nURL: url\n\n内容摘要：...\n\n[2] ...
    """
    query = (query or "").strip()
    if not query:
        return "请提供搜索/调研问题。"
    # 1) 搜索
    try:
        from ddgs import DDGS
        results = list(DDGS().text(query, max_results=MAX_SEARCH_RESULTS))
    except Exception as e:
        try:
            from langchain_community.tools import DuckDuckGoSearchResults
            tool = DuckDuckGoSearchResults(max_results=MAX_SEARCH_RESULTS)
            raw = tool.invoke(query)
            if isinstance(raw, str):
                return f"搜索完成但无法解析为链接列表，请直接参考：\n{raw[:3000]}"
            results = [{"title": getattr(r, "title", r.get("title", "")), "href": getattr(r, "link", r.get("href", r.get("link", ""))), "body": getattr(r, "snippet", r.get("body", ""))} for r in (raw if isinstance(raw, list) else [raw])]
        except Exception as e2:
            return f"搜索失败: {e}；备用也失败: {e2}"
    if not results:
        return "未找到任何搜索结果，请换一个问法或稍后重试。"
    # 统一为 list[dict] 且含 href
    rows = []
    for r in results:
        if isinstance(r, dict):
            href = (r.get("href") or r.get("link") or "").strip()
            title = (r.get("title") or "").strip()
            body = (r.get("body") or r.get("snippet") or "").strip()
        else:
            href = (getattr(r, "href", None) or getattr(r, "link", None) or "").strip()
            title = (getattr(r, "title", None) or "").strip()
            body = (getattr(r, "body", None) or getattr(r, "snippet", None) or "").strip()
        if href:
            rows.append({"title": title or href, "href": href, "body": body})
    # 按 href 去重保序
    seen = set()
    unique = []
    for r in rows:
        if r["href"] not in seen:
            seen.add(r["href"])
            unique.append(r)
    urls_to_fetch = [u["href"] for u in unique[:max_fetch]]
    # 2) 并行抓取
    fetched = {}
    with ThreadPoolExecutor(max_workers=3) as ex:
        futs = {ex.submit(_fetch_one, url): url for url in urls_to_fetch}
        for fut in as_completed(futs):
            url, raw = fut.result()
            fetched[url] = raw
    # 3) 拼接输出
    meta_by_url = {u["href"]: u for u in unique}
    parts = ["根据搜索与抓取：\n"]
    for i, url in enumerate(urls_to_fetch, 1):
        meta = meta_by_url.get(url, {})
        title = meta.get("title", url)
        raw = fetched.get(url, "")
        text = _extract_main_text(raw) if raw and not raw.startswith("[抓取失败") else (raw or "(无正文)")
        if len(text) > MAX_TEXT_PER_PAGE:
            text = text[:MAX_TEXT_PER_PAGE] + "\n…"
        parts.append(f"[{i}] {title}\nURL: {url}\n\n{text}\n")
    return "\n".join(parts).strip()
