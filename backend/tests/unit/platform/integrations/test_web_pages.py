"""Web pages as text for agent context (S3.4b)."""

from work_assistant.platform.integrations.infrastructure.web_pages import html_to_text


def test_html_keeps_headings_lists_tables_and_code_and_drops_the_rest() -> None:
    title, text = html_to_text(
        "<html><head><title> Guide \n</title><style>p{}</style></head><body>"
        "<header>Logo</header><h2>Paging</h2><p>Use a   cursor.</p>"
        "<ul><li>first</li><li>second</li></ul>"
        "<table><tr><th>a</th><td>1</td></tr></table>"
        "<pre>x = 1\n  y = 2</pre><footer>©</footer></body></html>"
    )
    assert title == "Guide"
    assert "## Paging" in text
    assert "Use a cursor." in text
    assert "- first\n- second" in text
    assert "| a | 1" in text
    assert "x = 1\n  y = 2" in text
    assert "Logo" not in text
    assert "©" not in text
