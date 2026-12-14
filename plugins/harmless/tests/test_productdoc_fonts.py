"""productdoc setup vendors the stylesheets and fonts an app's layout loads, so previews never reach the network."""

import hashlib
import re
import threading
from collections.abc import Callable, Iterator
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

import productdoc_fonts
from productdoc_fonts import FontError, local_name, vendor

CSS_URL = "https://fonts.example.com/css2?family=Inter"
FONT_URL = "https://static.example.com/inter/v1/inter.woff2"
OTHER_CSS = "https://cdn.example.com/webfont/stylesheet.css"


def name(url: str, suffix: str) -> str:
    """The file name the vendored copy of url gets."""
    return hashlib.sha256(url.encode()).hexdigest()[:16] + suffix


def fake_fetch(files: dict[str, bytes]) -> Callable[[str], bytes]:
    """A fetch that serves the given URLs and fails for any other."""

    def fetch(url: str) -> bytes:
        if url not in files:
            raise FontError(f"could not download {url}: 404")
        return files[url]

    return fetch


def test_local_name_keeps_the_extension_and_hashes_the_url() -> None:
    assert (local_name(FONT_URL), local_name(CSS_URL)) == (name(FONT_URL, ".woff2"), name(CSS_URL, ".css"))


def test_a_stylesheet_and_its_fonts_are_saved_and_rewritten(tmp_path: Path) -> None:
    css = f"@font-face {{ font-family: Inter; src: url({FONT_URL}) format('woff2'); }}\n".encode()

    hrefs = vendor([CSS_URL], tmp_path, fake_fetch({CSS_URL: css, FONT_URL: b"font"}))

    stylesheet = tmp_path / "vendor" / "fonts.example.com" / name(CSS_URL, ".css")
    assert hrefs == [f"./vendor/fonts.example.com/{name(CSS_URL, '.css')}"]
    assert stylesheet.read_text() == f"@font-face {{ font-family: Inter; src: url(../static.example.com/{name(FONT_URL, '.woff2')}) format('woff2'); }}\n"
    assert (tmp_path / "vendor" / "static.example.com" / name(FONT_URL, ".woff2")).read_bytes() == b"font"


def test_relative_and_quoted_urls_are_resolved_against_the_stylesheet(tmp_path: Path) -> None:
    relative = "https://cdn.example.com/webfont/dazzed-medium.woff2"
    css = b'@font-face { src: url("dazzed-medium.woff2") format("woff2"), url(\'dazzed-medium.woff2\'); }\n'

    vendor([OTHER_CSS], tmp_path, fake_fetch({OTHER_CSS: css, relative: b"d"}))

    local = name(relative, ".woff2")
    assert (tmp_path / "vendor" / "cdn.example.com" / name(OTHER_CSS, ".css")).read_text() == f'@font-face {{ src: url("{local}") format("woff2"), url(\'{local}\'); }}\n'


def test_data_urls_are_left_alone(tmp_path: Path) -> None:
    css = b"@font-face { src: url(data:font/woff2;base64,AAAA); }\n"

    vendor([OTHER_CSS], tmp_path, fake_fetch({OTHER_CSS: css}))

    assert (tmp_path / "vendor" / "cdn.example.com" / name(OTHER_CSS, ".css")).read_bytes() == css


def test_an_import_is_followed_one_level(tmp_path: Path) -> None:
    inner = "https://cdn.example.com/webfont/inner.css"
    deeper = "https://cdn.example.com/webfont/deeper.css"
    css = b'@import url("inner.css");\nbody { color: red; }\n'
    inner_css = b'@import "deeper.css";\n@font-face { src: url(inner.woff2); }\n'
    files = {OTHER_CSS: css, inner: inner_css, "https://cdn.example.com/webfont/inner.woff2": b"i"}

    vendor([OTHER_CSS], tmp_path, fake_fetch(files))

    host = tmp_path / "vendor" / "cdn.example.com"
    assert (host / name(OTHER_CSS, ".css")).read_text() == f'@import url("{name(inner, ".css")}");\nbody {{ color: red; }}\n'
    assert (host / name(inner, ".css")).read_text() == f'@import "{deeper}";\n@font-face {{ src: url({name("https://cdn.example.com/webfont/inner.woff2", ".woff2")}); }}\n'


def test_a_failed_download_names_the_url_and_writes_nothing(tmp_path: Path) -> None:
    other_font = "https://static.example.com/inter/v1/bold.woff2"
    css = f"src: url({FONT_URL}); src: url({other_font});".encode()

    with pytest.raises(FontError, match=f"^could not download {other_font}: 404$"):
        vendor([OTHER_CSS, CSS_URL], tmp_path, fake_fetch({OTHER_CSS: b"body {}", CSS_URL: css, FONT_URL: b"font"}))

    assert list(tmp_path.iterdir()) == []


def test_a_failed_parent_leaves_no_imported_stylesheet(tmp_path: Path) -> None:
    inner = "https://cdn.example.com/webfont/inner.css"
    css = f'@import "inner.css";\nsrc: url({FONT_URL});'.encode()

    with pytest.raises(FontError):
        vendor([OTHER_CSS], tmp_path, fake_fetch({OTHER_CSS: css, inner: b"body {}"}))

    assert list(tmp_path.iterdir()) == []


def test_a_stylesheet_that_is_not_utf8_is_refused(tmp_path: Path) -> None:
    with pytest.raises(FontError, match=f"^{re.escape(CSS_URL)} is not UTF-8$"):
        vendor([CSS_URL], tmp_path, fake_fetch({CSS_URL: b"\xff\xfe body"}))


def test_a_vendored_file_is_not_downloaded_again(tmp_path: Path) -> None:
    css = f"src: url({FONT_URL})".encode()
    vendor([CSS_URL], tmp_path, fake_fetch({CSS_URL: css, FONT_URL: b"font"}))

    hrefs = vendor([CSS_URL], tmp_path, fake_fetch({}))

    assert hrefs == [f"./vendor/fonts.example.com/{name(CSS_URL, '.css')}"]


@pytest.fixture
def server(tmp_path: Path) -> Iterator[str]:
    """An HTTP server on 127.0.0.1 serving the folder tmp_path/site; yields its base URL."""
    site = tmp_path / "site"
    site.mkdir()
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietHandler, directory=str(site)))
    thread = threading.Thread(target=httpd.serve_forever)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_address[1]}"
    finally:
        httpd.shutdown()
        thread.join(timeout=2)
        httpd.server_close()


class QuietHandler(SimpleHTTPRequestHandler):
    """Serves files without logging each request to stderr."""

    def log_message(self, *_args: object) -> None:
        """Logs nothing."""


def test_fetch_url_returns_the_body(server: str, tmp_path: Path) -> None:
    (tmp_path / "site" / "a.css").write_text("abc")

    assert productdoc_fonts.fetch_url(f"{server}/a.css") == b"abc"


def test_fetch_url_refuses_a_file_over_the_limit(server: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "site" / "a.css").write_text("abcdef")
    monkeypatch.setattr(productdoc_fonts, "MAX_BYTES", 3)

    with pytest.raises(FontError, match=r" is over 10 MB$"):
        productdoc_fonts.fetch_url(f"{server}/a.css")


def test_fetch_url_reports_a_missing_file(server: str) -> None:
    with pytest.raises(FontError, match=r"^could not download http://127\.0\.0\.1:\d+/x\.css: HTTP 404$"):
        productdoc_fonts.fetch_url(f"{server}/x.css")


@pytest.mark.parametrize("url", ["file:///etc/hostname", "data:text/css,abc", "https:///x.css", "http://fonts.example.com/a.css", "http://localhost.example.com/a.css"])
def test_fetch_url_refuses_anything_but_https_and_local_http(url: str) -> None:
    with pytest.raises(FontError, match=f"^could not download {re.escape(url)}: only https, or http on 127.0.0.1$"):
        productdoc_fonts.fetch_url(url)


def test_fetch_url_turns_a_network_error_into_a_font_error() -> None:
    with pytest.raises(FontError, match="^could not download http://127.0.0.1:9/x.css: "):
        productdoc_fonts.fetch_url("http://127.0.0.1:9/x.css")
