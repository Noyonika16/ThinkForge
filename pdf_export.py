"""Turn a Markdown report into a PDF: Markdown -> HTML -> headless Chromium."""
import re
import tempfile
from pathlib import Path

from markdown_it import MarkdownIt

from browser import use_browser

FONTS = Path(__file__).resolve().parent / "fonts"

# Raw HTML stays off and images are disabled, because the report text is untrusted.
_markdown = MarkdownIt("commonmark", {"html": False}).enable("table").disable("image")


def _font(family: str, filename: str, weight: str = "400") -> str:
    return (
        f"@font-face {{ font-family: '{family}'; font-weight: {weight}; "
        f"src: url('{(FONTS / filename).as_uri()}'); }}"
    )


CSS = "\n".join([
    _font("Noto Sans", "NotoSans-Regular.ttf"),
    _font("Noto Sans", "NotoSans-Bold.ttf", "700"),
    _font("Noto Sans Devanagari", "NotoSansDevanagari-Regular.ttf"),
    _font("Noto Sans Devanagari", "NotoSansDevanagari-Bold.ttf", "700"),
    _font("Noto Sans SC", "NotoSansSC-Regular.otf"),
    _font("DejaVu Sans", "DejaVuSans.ttf"),
    """
body { font: 10.5pt/1.55 'Noto Sans', 'Noto Sans Devanagari', 'Noto Sans SC', 'DejaVu Sans', sans-serif;
       color: #1a1a1a; overflow-wrap: break-word; }
h1 { font-size: 20pt; line-height: 1.25; }
h2 { font-size: 14pt; margin-top: 1.4em; }
h3 { font-size: 12pt; }
h1, h2, h3, h4 { break-after: avoid; }
a { color: #810B38; }
table { width: 100%; max-width: 100%; border-collapse: collapse; margin: 1em 0; font-size: 9.5pt; }
th, td { border: 1px solid #999; padding: 5px 7px; text-align: left; vertical-align: top; }
th { background: #eee; }
tr { break-inside: avoid; }
pre { white-space: pre-wrap; background: #f5f5f5; padding: 8px; }
""",
])


def _break_long_words(html: str) -> str:
    """Let very long words, such as URLs, wrap so a table cannot run off the page."""
    def split(match):
        return "<wbr>".join(re.findall(r".{1,20}", match.group()))

    parts = re.split(r"(<[^>]*>)", html)  # odd items are tags, which stay untouched
    parts[::2] = [re.sub(r"[^\s&;]{30,}", split, part) for part in parts[::2]]
    return "".join(parts)


def markdown_to_html(text: str) -> str:
    body = _break_long_words(_markdown.render(text))
    # Models often use <br> inside table cells. It is the only tag let through.
    body = re.sub(r"&lt;br\s*/?&gt;", "<br>", body)
    return f'<!DOCTYPE html><html><head><meta charset="utf-8"><style>{CSS}</style></head><body>{body}</body></html>'


def create_pdf(text: str) -> bytes:
    with tempfile.TemporaryDirectory() as folder:
        html_file = Path(folder) / "report.html"
        html_file.write_text(markdown_to_html(text), encoding="utf-8")

        async def task(browser):
            page = await browser.new_page()
            await page.goto(html_file.as_uri())
            await page.evaluate("document.fonts.ready.then(() => true)")
            return await page.pdf(
                format="A4",
                print_background=True,
                margin={"top": "18mm", "bottom": "18mm", "left": "17mm", "right": "17mm"},
            )

        return use_browser(task)
