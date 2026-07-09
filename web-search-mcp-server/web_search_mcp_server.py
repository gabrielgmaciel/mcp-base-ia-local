#!/usr/bin/env python3
"""Small MCP server that gives local models basic web search and page reading tools."""

from __future__ import annotations

from html.parser import HTMLParser
import html
import json
import datetime as dt
import re
import sys
from typing import Any
from urllib import error, parse, request


SERVER_NAME = "web-search-mcp-server"
SERVER_VERSION = "0.1.0"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"
)
MAX_FETCH_CHARS = 12000


def json_response(message_id: Any, result: Any = None, error_obj: Any = None) -> dict[str, Any]:
    response: dict[str, Any] = {"jsonrpc": "2.0", "id": message_id}
    if error_obj is not None:
        response["error"] = error_obj
    else:
        response["result"] = result
    return response


def send(message: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(message, ensure_ascii=False, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def text_content(text: str) -> dict[str, str]:
    return {"type": "text", "text": text}


def tool_result(text: str) -> dict[str, Any]:
    return {"content": [text_content(text)]}


def source_grounding_warning() -> str:
    return (
        "SOURCE GROUNDING RULES:\n"
        "- Use only the search results, URLs, snippets, and fetched page text returned by tools.\n"
        "- Do not invent headlines, quotes, dates, events, or sources.\n"
        "- Do not create simulated/fictitious news.\n"
        "- If the results are insufficient, say that no reliable result was found and ask to refine the query.\n"
        "- For a summary with details, call fetch_url on the most relevant result URLs first.\n"
    )


def current_datetime_text() -> str:
    now = dt.datetime.now().astimezone()
    weekday_pt = {
        0: "segunda-feira",
        1: "terca-feira",
        2: "quarta-feira",
        3: "quinta-feira",
        4: "sexta-feira",
        5: "sabado",
        6: "domingo",
    }[now.weekday()]
    return (
        "Current local date/time:\n"
        f"- ISO: {now.isoformat()}\n"
        f"- Date: {now:%Y-%m-%d}\n"
        f"- Time: {now:%H:%M:%S}\n"
        f"- Weekday: {weekday_pt}\n"
        f"- Timezone: {now.tzname() or 'local'}"
    )


def looks_like_current_datetime_query(query: str) -> bool:
    normalized = query.casefold()
    exact_datetime_questions = [
        "que dia é hoje",
        "que dia e hoje",
        "qual é a data de hoje",
        "qual e a data de hoje",
        "qual a data de hoje",
        "data atual",
        "dia atual",
        "hora atual",
        "horário atual",
        "horario atual",
        "que horas",
        "current date",
        "current time",
        "now",
    ]
    if any(term in normalized for term in exact_datetime_questions):
        return True

    stripped = re.sub(r"[^\w\s]", " ", normalized)
    words = stripped.split()
    return words in (["hoje"], ["today"], ["agora"], ["now"])


def looks_like_temporal_web_query(query: str) -> bool:
    normalized = query.casefold()
    temporal_terms = [
        "hoje",
        "ontem",
        "anteontem",
        "agora",
        "recentemente",
        "recente",
        "atual",
        "atuais",
        "atualizado",
        "atualizada",
        "último",
        "ultima",
        "última",
        "ultimas",
        "últimas",
        "semana",
        "domingo",
        "segunda",
        "terça",
        "terca",
        "quarta",
        "quinta",
        "sexta",
        "sábado",
        "sabado",
        "today",
        "yesterday",
        "recent",
        "latest",
        "updated",
        "current",
    ]
    return any(term in normalized for term in temporal_terms)


def http_get(url: str, timeout: int = 20) -> tuple[str, str]:
    req = request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"})
    try:
        with request.urlopen(req, timeout=timeout) as resp:
            content_type = resp.headers.get("content-type", "")
            charset = resp.headers.get_content_charset() or "utf-8"
            body = resp.read(2_000_000)
    except error.HTTPError as exc:
        raise RuntimeError(f"HTTP {exc.code} while fetching {url}") from exc
    except error.URLError as exc:
        raise RuntimeError(f"Could not fetch {url}: {exc}") from exc
    return body.decode(charset, errors="replace"), content_type


class DuckDuckGoParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.results: list[dict[str, str]] = []
        self._in_link = False
        self._href = ""
        self._title_parts: list[str] = []
        self._snippet_parts: list[str] = []
        self._in_snippet = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_dict = {key: value or "" for key, value in attrs}
        classes = attrs_dict.get("class", "")
        if tag == "a" and "result__a" in classes:
            self._in_link = True
            self._href = attrs_dict.get("href", "")
            self._title_parts = []
        elif "result__snippet" in classes:
            self._in_snippet = True
            self._snippet_parts = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._in_link:
            title = clean_text("".join(self._title_parts))
            href = normalize_ddg_url(self._href)
            if title and href:
                self.results.append({"title": title, "url": href, "snippet": ""})
            self._in_link = False
            self._href = ""
            self._title_parts = []
        elif self._in_snippet and tag in {"a", "div"}:
            snippet = clean_text("".join(self._snippet_parts))
            if snippet and self.results and not self.results[-1].get("snippet"):
                self.results[-1]["snippet"] = snippet
            self._in_snippet = False
            self._snippet_parts = []

    def handle_data(self, data: str) -> None:
        if self._in_link:
            self._title_parts.append(data)
        elif self._in_snippet:
            self._snippet_parts.append(data)


class TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.title = ""
        self._in_title = False
        self._skip_depth = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "title":
            self._in_title = True
        if tag in {"script", "style", "noscript", "svg"}:
            self._skip_depth += 1
        if tag in {"p", "br", "li", "h1", "h2", "h3", "article", "section"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
        if tag in {"script", "style", "noscript", "svg"} and self._skip_depth > 0:
            self._skip_depth -= 1
        if tag in {"p", "li", "h1", "h2", "h3"}:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
        if self._skip_depth == 0:
            self.parts.append(data)


def clean_text(value: str) -> str:
    value = html.unescape(value)
    value = re.sub(r"\s+", " ", value)
    return value.strip()


def normalize_ddg_url(url: str) -> str:
    if not url:
        return ""
    url = html.unescape(url)
    if url.startswith("//"):
        url = "https:" + url
    parsed = parse.urlparse(url)
    if parsed.path.startswith("/l/"):
        query = parse.parse_qs(parsed.query)
        if query.get("uddg"):
            return query["uddg"][0]
    return url


def web_search(query: str, max_results: int = 5) -> list[dict[str, str]]:
    params = parse.urlencode({"q": query})
    html_body, _ = http_get(f"https://html.duckduckgo.com/html/?{params}", timeout=25)
    parser = DuckDuckGoParser()
    parser.feed(html_body)
    return parser.results[: max(1, min(max_results, 10))]


def fetch_url(url: str, max_chars: int = MAX_FETCH_CHARS) -> dict[str, str]:
    if not url.startswith(("http://", "https://")):
        raise ValueError("Only http:// and https:// URLs are supported.")
    body, content_type = http_get(url, timeout=25)
    extractor = TextExtractor()
    extractor.feed(body)
    text = clean_text(" ".join(extractor.parts))
    title = clean_text(extractor.title)
    return {
        "url": url,
        "content_type": content_type,
        "title": title,
        "text": text[: max(1000, min(max_chars, 50000))],
    }


TOOLS: list[dict[str, Any]] = [
    {
        "name": "get_current_datetime",
        "title": "Get Current Date And Time",
        "description": "Return the current local date, time, weekday, and timezone. Use this before answering questions like 'what day is today', 'today', 'now', or 'current date'.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "current_date",
        "title": "Current Date",
        "description": "Alias for get_current_datetime. Use this for 'what day is today', 'today', 'current date', and date questions.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "current_time",
        "title": "Current Time",
        "description": "Alias for get_current_datetime. Use this for 'what time is it', 'now', 'current time', and time questions.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "news_search",
        "title": "News Search",
        "description": "Search the web for recent/current news. Use this for news requests and for questions with temporal terms such as hoje, ontem, recentemente, atualizado, domingo, this week, latest, current. The answer must be based only on returned URLs/snippets or on pages opened with fetch_url; never invent simulated news.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "News search query."},
                "max_results": {"type": "integer", "minimum": 1, "maximum": 10, "default": 5},
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    {
        "name": "web_search",
        "title": "Web Search",
        "description": "Search the web for public information. Use this for current/recent questions with terms such as hoje, ontem, recentemente, atualizado, domingo, latest, current, updated. Do not use model memory for these. For pure current local date/time questions, use get_current_datetime/current_date/current_time. Answers must be grounded only in returned URLs/snippets or pages opened with fetch_url.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query."},
                "max_results": {"type": "integer", "minimum": 1, "maximum": 10, "default": 5},
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    {
        "name": "fetch_url",
        "title": "Fetch URL",
        "description": "Open a web page URL and extract readable text for the model to cite or summarize.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "HTTP or HTTPS URL to read."},
                "max_chars": {"type": "integer", "minimum": 1000, "maximum": 50000, "default": MAX_FETCH_CHARS},
            },
            "required": ["url"],
            "additionalProperties": False,
        },
    },
]


def call_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    if name in {"get_current_datetime", "current_date", "current_time"}:
        return tool_result(current_datetime_text())

    if name in {"web_search", "news_search"}:
        query = str(args["query"])
        if looks_like_current_datetime_query(query) and not looks_like_temporal_web_query(
            query.replace("que dia é hoje", "").replace("que dia e hoje", "")
        ):
            return tool_result(
                "This query asks for the current local date/time, which should not be answered from web search.\n"
                "Use get_current_datetime/current_date/current_time for this question.\n\n"
                f"{current_datetime_text()}"
            )
        results = web_search(query, int(args.get("max_results", 5)))
        if not results:
            return tool_result(source_grounding_warning() + "\nNo search results found.")
        lines = [source_grounding_warning(), "SEARCH RESULTS:"]
        for index, result in enumerate(results, start=1):
            snippet = f"\n   {result['snippet']}" if result.get("snippet") else ""
            lines.append(f"{index}. {result['title']}\n   {result['url']}{snippet}")
        return tool_result("\n".join(lines))

    if name == "fetch_url":
        page = fetch_url(str(args["url"]), int(args.get("max_chars", MAX_FETCH_CHARS)))
        title = f"Title: {page['title']}\n" if page.get("title") else ""
        return tool_result(
            source_grounding_warning()
            + "\nFETCHED PAGE:\n"
            + f"URL: {page['url']}\n{title}Content-Type: {page['content_type']}\n\n{page['text']}"
        )

    raise ValueError(f"Unknown tool: {name}")


def handle_request(message: dict[str, Any]) -> dict[str, Any] | None:
    message_id = message.get("id")
    method = message.get("method")

    if method == "initialize":
        return json_response(
            message_id,
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
            },
        )

    if method == "notifications/initialized":
        return None

    if method == "ping":
        return json_response(message_id, {})

    if method == "tools/list":
        return json_response(message_id, {"tools": TOOLS})

    if method == "tools/call":
        params = message.get("params") or {}
        name = params.get("name")
        args = params.get("arguments") or {}
        try:
            return json_response(message_id, call_tool(name, args))
        except Exception as exc:
            return json_response(
                message_id,
                {"content": [text_content(f"Tool {name} failed: {exc}")], "isError": True},
            )

    if message_id is None:
        return None

    return json_response(message_id, error_obj={"code": -32601, "message": f"Method not found: {method}"})


def main() -> int:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            response = handle_request(json.loads(line))
            if response is not None:
                send(response)
        except Exception as exc:
            send(json_response(None, error_obj={"code": -32603, "message": f"Internal error: {exc}"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
