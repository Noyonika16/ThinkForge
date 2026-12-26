"""Web search, paper search and page reading."""
import asyncio
import io
import ipaddress
import logging
import os
import re
import socket
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from urllib.parse import urljoin, urlsplit

import requests
from bs4 import BeautifulSoup
from cachetools import TTLCache
from pypdf import PdfReader
from tavily import TavilyClient

from browser import use_browser

log = logging.getLogger(__name__)

MAX_BYTES = 15_000_000
MIN_CHARS = 300
CHUNK_CHARS = 800
CHUNKS_PER_PAGE = 4
BLOCK_PAGE = re.compile(r"verify (that )?you are (a )?human|captcha|access denied|unusual traffic", re.I)

_pages = TTLCache(maxsize=500, ttl=3600)
_pages_lock = Lock()


class ScrapeError(Exception):
    pass


def search_web(query: str) -> list[dict]:
    """Return web results, best match first."""
    response = TavilyClient(api_key=os.getenv("TAVILY_API_KEY")).search(
        query=query, max_results=10, search_depth="advanced"
    )
    return [{"title": r["title"], "url": r["url"], "snippet": r["content"]} for r in response["results"]]


def find_papers(query: str) -> list[dict]:
    """Return academic papers from OpenAlex, with links and abstracts."""
    params = {"search": query, "per_page": 5}
    if os.getenv("OPENALEX_API_KEY"):
        params["api_key"] = os.getenv("OPENALEX_API_KEY")
    response = requests.get("https://api.openalex.org/works", params=params, timeout=15)
    if not response.ok:  # raise_for_status() would put the key in the log
        raise RuntimeError(f"OpenAlex returned HTTP {response.status_code}")
    papers = []
    for work in response.json()["results"]:
        words = sorted(
            (position, word)
            for word, positions in (work.get("abstract_inverted_index") or {}).items()
            for position in positions
        )
        authors = ", ".join(a["author"]["display_name"] for a in work.get("authorships", [])[:3])
        open_copy = work.get("best_oa_location") or {}
        papers.append({
            "title": work.get("display_name") or "Untitled",
            "url": open_copy.get("pdf_url") or open_copy.get("landing_page_url") or work.get("doi") or work["id"],
            "snippet": f"Paper by {authors} ({work.get('publication_year')}). " + " ".join(w for _, w in words),
        })
    return papers


def is_public(url: str) -> bool:
    """False for anything but http(s), and for addresses inside a private network."""
    try:
        parts = urlsplit(url)
        port = parts.port or 443
        addresses = {info[4][0] for info in socket.getaddrinfo(parts.hostname, port)}
        return parts.scheme in ("http", "https") and all(
            ipaddress.ip_address(a).is_global for a in addresses
        )
    except (OSError, ValueError):
        return False


def _download(url: str) -> tuple[str, str, bytes]:
    """Return (final URL, content type, body), checking the address after every redirect."""
    deadline = time.monotonic() + 20
    for _ in range(5):
        if not is_public(url):
            raise ScrapeError("not a public address")
        with requests.get(
            url, timeout=8, stream=True, allow_redirects=False, headers={"User-Agent": "Mozilla/5.0"}
        ) as response:
            if response.is_redirect:
                url = urljoin(url, response.headers["location"])
                continue
            if response.status_code != 200:
                raise ScrapeError(f"HTTP {response.status_code}")
            body = b""
            for part in response.iter_content(65536):
                body += part
                if len(body) > MAX_BYTES or time.monotonic() > deadline:
                    raise ScrapeError("too large or too slow")
            return url, response.headers.get("content-type", "").lower(), body
    raise ScrapeError("too many redirects")


def _html_text(html: bytes | str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header", "noscript"]):
        tag.decompose()
    return soup.get_text(separator=" ", strip=True)


def _usable(text: str) -> bool:
    return len(text) >= MIN_CHARS and not (len(text) < 2000 and BLOCK_PAGE.search(text))


def _read(url: str) -> tuple[str, str]:
    """Return (text, URL to open in the browser if the text is too short)."""
    try:
        final_url, kind, body = _download(url)
        if "pdf" in kind or body.startswith(b"%PDF"):
            return " ".join(p.extract_text() for p in PdfReader(io.BytesIO(body)).pages[:30]), ""
        if kind and "html" not in kind and "text/plain" not in kind:
            raise ScrapeError(f"unsupported type {kind}")
        text = _html_text(body)
        return text, "" if _usable(text) else final_url
    except Exception as exc:
        log.info("could not read %s: %s", url, exc)
        return "", ""


async def _guard(route):
    """Let the browser load only what a page's text needs, and only from public addresses."""
    request = route.request
    try:
        if request.resource_type in ("image", "media", "font") or not await asyncio.to_thread(is_public, request.url):
            return await route.abort()
        response = await route.fetch(max_redirects=0)
        if 300 <= response.status < 400:  # a redirect could lead to a private address
            return await route.abort()
        await route.fulfill(response=response)
    except Exception:
        await route.abort()


def _render(urls: list[str]) -> list[str]:
    """Open pages side by side in one browser and return their text."""
    async def task(browser):
        context = await browser.new_context(service_workers="block")
        await context.route("**/*", _guard)
        await context.route_web_socket("**/*", lambda socket: socket.close())

        async def render(url):
            page = await context.new_page()
            await page.goto(url, timeout=15000, wait_until="domcontentloaded")
            await page.wait_for_timeout(2000)
            return _html_text(await page.content())

        results = await asyncio.gather(
            *(asyncio.wait_for(render(url), 20) for url in urls), return_exceptions=True
        )
        return [r if isinstance(r, str) else "" for r in results]

    try:
        return use_browser(task)
    except Exception as exc:
        log.warning("browser unavailable: %s", exc)
        return [""] * len(urls)


def read_pages(urls: list[str]) -> dict[str, str]:
    """Read pages in parallel. Pages that could not be read are left out."""
    with _pages_lock:
        found = {url: _pages[url] for url in urls if url in _pages}
    todo = [url for url in urls if url not in found]
    if todo:
        with ThreadPoolExecutor(max_workers=8) as pool:
            read = dict(zip(todo, pool.map(_read, todo)))
        to_render = {url: final for url, (_, final) in read.items() if final}
        texts = {url: text for url, (text, _) in read.items()}
        if to_render:
            texts.update(zip(to_render, _render(list(to_render.values()))))
        new = {url: text for url, text in texts.items() if _usable(text)}
        with _pages_lock:
            _pages.update(new)
        found.update(new)
    return found


def best_chunks(text: str, query: str) -> str:
    """Keep the parts of a long page that mention the query most, in page order."""
    text = " ".join(text.split())
    chunks = re.findall(rf".{{1,{CHUNK_CHARS}}}(?:\s|$)|\S{{{CHUNK_CHARS}}}", text)
    words = set(re.findall(r"\w{3,}", query.lower()))
    ranked = sorted(range(len(chunks)), key=lambda i: -sum(w in chunks[i].lower() for w in words))
    return " … ".join(chunks[i].strip() for i in sorted(ranked[:CHUNKS_PER_PAGE]))
