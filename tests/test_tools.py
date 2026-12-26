import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

import pdf_export
import tools

LONG = "Useful words about the topic. " * 30


@pytest.fixture
def site(monkeypatch):
    class Site(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            status, kind, body = {
                "/403": (403, "text/html", LONG.encode()),
                "/human": (200, "text/html", b"Verify you are human. " * 30),
                "/pdf": (200, "application/pdf", self.server.pdf),
                "/js": (200, "text/html", f"<p id=a></p><script>a.textContent='{LONG}'</script>".encode()),
                "/image": (200, "image/png", b"x" * 999),
            }.get(self.path, (200, "text/html", f"<p>{LONG}</p>".encode()))
            if self.path == "/redirect":
                status = 302
            self.server.hits.append(self.path)
            self.send_response(status)
            if status == 302:
                self.send_header("location", "http://169.254.169.254/secret")
            if self.path.startswith("/slow"):
                time.sleep(0.5)
            self.send_header("content-type", kind)
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    server.hits, server.pdf = [], b""
    threading.Thread(target=server.serve_forever, daemon=True).start()
    server.url = f"http://127.0.0.1:{server.server_port}"
    real = tools.is_public
    monkeypatch.setattr(tools, "is_public", lambda url: url.startswith(server.url) or real(url))
    tools._pages.clear()
    yield server
    server.shutdown()


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/", "http://localhost/", "http://10.0.0.1/", "http://169.254.169.254/",
    "http://[::1]/", "http://2130706433/", "file:///etc/passwd", "ftp://8.8.8.8/", "nonsense",
])
def test_private_addresses_are_refused(url):
    assert not tools.is_public(url)


def test_public_address_is_allowed():
    assert tools.is_public("https://8.8.8.8/")


@pytest.mark.parametrize("path", ["/403", "/image", "/redirect"])
def test_unusable_pages_are_left_out(site, path):
    assert tools.read_pages([site.url + path]) == {}


def test_pages_are_read_together_and_cached(site):
    urls = [f"{site.url}/slow{i}" for i in range(8)]
    started = time.monotonic()
    assert len(tools.read_pages(urls)) == 8
    assert time.monotonic() - started < 2
    tools.read_pages(urls)
    assert len(site.hits) == 8


def test_browser_is_used_only_for_script_pages_and_blocks(site):
    try:
        tools.use_browser(lambda browser: browser.new_page())
    except Exception:
        pytest.skip("Chromium is not installed")
    assert list(tools.read_pages([site.url + "/js", site.url + "/human"])) == [site.url + "/js"]


def test_pdf_text_is_read(site):
    try:
        site.pdf = pdf_export.create_pdf(LONG)
    except Exception:
        pytest.skip("Chromium is not installed")
    assert "Useful words" in tools.read_pages([site.url + "/pdf"])[site.url + "/pdf"]


def test_relevant_parts_of_a_long_page_are_kept():
    text = "filler text " * 2000 + "The fusion reactor made 5 MW. " + "filler text " * 2000
    kept = tools.best_chunks(text, "fusion reactor")
    assert "5 MW" in kept and len(kept) < 4000


def test_papers(monkeypatch):
    class Response:
        ok = True

        def json(self):
            return {"results": [
                {"id": "https://openalex.org/W1", "display_name": "A", "publication_year": 2025, "doi": "https://doi.org/1",
                 "authorships": [{"author": {"display_name": "Bo"}}], "best_oa_location": None,
                 "abstract_inverted_index": {"world": [1], "Hello": [0]}},
                {"id": "https://openalex.org/W2", "display_name": None, "doi": None, "abstract_inverted_index": None},
            ]}

    monkeypatch.setattr(tools.requests, "get", lambda *a, **k: Response())
    first, second = tools.find_papers("x")
    assert first["url"] == "https://doi.org/1" and first["snippet"] == "Paper by Bo (2025). Hello world"
    assert second["url"] == "https://openalex.org/W2"
