import pytest

import pdf_export


def test_markdown_is_converted():
    html = pdf_export.markdown_to_html(
        "# C# language\n\n**bold**\n\n| a | b | c |\n|---|---|---|\n| 1 |  | 3<br>4 |"
    )
    assert "<h1>C# language</h1>" in html
    assert "<strong>bold</strong>" in html
    assert "<td>1</td>\n<td></td>\n<td>3<br>4</td>" in html
    assert "---" not in html


def test_untrusted_markup_is_not_active():
    html = pdf_export.markdown_to_html("<script>x</script> ![i](http://evil/x.png) [l](javascript:x)")
    assert "<script" not in html and "<img" not in html and 'href="javascript' not in html


def test_real_pdf():
    try:
        pdf = pdf_export.create_pdf("Hello नमस्ते 中文\n\n| a | b |\n|---|---|\n| 1 | 2 |")
    except Exception as exc:
        if "playwright install" not in str(exc):
            raise
        pytest.skip("Chromium is not installed")
    assert pdf.startswith(b"%PDF")


def test_long_words_can_wrap_but_links_stay_whole():
    url = "https://example.com/" + "a" * 60
    html = pdf_export.markdown_to_html(f"[{url}]({url})")
    assert f'href="{url}"' in html
    assert "<wbr>" in html
