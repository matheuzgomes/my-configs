"""Vendors the stylesheets and fonts a productdoc preview loads, so previews never reach the network."""

import hashlib
import http.client
import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from http import HTTPStatus
from pathlib import Path, PurePosixPath
from urllib.parse import SplitResult, urljoin, urlparse, urlsplit, urlunsplit

MAX_BYTES: int = 10 * 1024 * 1024
USER_AGENT: str = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
URL_RE: re.Pattern[str] = re.compile(r"""(@import\s+)?url\(\s*(['"]?)([^'")\s]+)\2\s*\)""")
CONNECTIONS: dict[str, type[http.client.HTTPConnection]] = {"http": http.client.HTTPConnection, "https": http.client.HTTPSConnection}
IMPORT_RE: re.Pattern[str] = re.compile(r"""(@import\s+(?:url\(\s*)?)(['"]?)([^'")\s]+)\2""")
PLAIN_HTTP_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "localhost"})


class FontError(Exception):
    """A stylesheet or font could not be downloaded or is larger than MAX_BYTES."""


@dataclass(slots=True)
class Vendoring:
    """The state of one vendor call: where its files go, how they are fetched, and what is downloaded so far."""

    public: Path
    fetch: Callable[[str], bytes]
    files: dict[Path, bytes] = field(default_factory=dict)


def fetch_url(url: str) -> bytes:
    """Download url over https, or over http from 127.0.0.1 or localhost, and return its body, refusing a body larger than MAX_BYTES."""
    try:
        status, body = _get(url)
    except (OSError, http.client.HTTPException) as exc:
        raise FontError(f"could not download {url}: {exc}") from exc
    if status != HTTPStatus.OK:
        raise FontError(f"could not download {url}: HTTP {status}")
    if len(body) > MAX_BYTES:
        raise FontError(f"{url} is over 10 MB")
    return body


def _get(url: str) -> tuple[int, bytes]:
    """Sends one GET for url and returns its status and at most MAX_BYTES + 1 bytes of its body."""
    parts: SplitResult = urlsplit(url)
    connection_class: type[http.client.HTTPConnection] | None = CONNECTIONS.get(parts.scheme)
    if connection_class is None or not parts.hostname or (parts.scheme == "http" and parts.hostname not in PLAIN_HTTP_HOSTS):
        raise FontError(f"could not download {url}: only https, or http on 127.0.0.1")
    connection: http.client.HTTPConnection = connection_class(parts.hostname, parts.port, timeout=30)
    try:
        connection.request("GET", urlunsplit(("", "", parts.path or "/", parts.query, "")), headers={"User-Agent": USER_AGENT})
        response: http.client.HTTPResponse = connection.getresponse()
        return response.status, response.read(MAX_BYTES + 1)
    finally:
        connection.close()


def local_name(url: str) -> str:
    """The file name a URL is vendored under: a hash of the URL plus its path suffix, or .css."""
    digest: str = hashlib.sha256(url.encode()).hexdigest()[:16]
    suffix: str = PurePosixPath(urlparse(url).path).suffix or ".css"
    return digest + suffix


def host_of(url: str) -> str:
    """The host a URL is served from, which names its vendor folder."""
    return urlparse(url).hostname or ""


def vendored_path(url: str, public: Path) -> Path:
    """Where the vendored copy of url lives under the public folder."""
    return public / "vendor" / host_of(url) / local_name(url)


def reference(sheet_url: str, target_url: str) -> str:
    """The path of target's vendored copy, relative to the folder of its stylesheet."""
    if host_of(target_url) == host_of(sheet_url):
        return local_name(target_url)
    return f"../{host_of(target_url)}/{local_name(target_url)}"


def _claimed(target: Path, batch: Vendoring) -> bool:
    """Whether target is already on disk or has been downloaded by this call."""
    return target in batch.files or target.exists()


def vendor_file(url: str, batch: Vendoring) -> None:
    """Download the file at url into the batch unless it is already on disk or downloaded."""
    target: Path = vendored_path(url, batch.public)
    if not _claimed(target, batch):
        batch.files[target] = batch.fetch(url)


def decode_sheet(url: str, data: bytes) -> str:
    """The text of a downloaded stylesheet, refused when its bytes are not UTF-8."""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise FontError(f"{url} is not UTF-8") from exc


def rewrite_urls(css: str, sheet_url: str, batch: Vendoring) -> str:
    """Vendor every url() file of a stylesheet and point the references at the copies."""

    def replace(match: re.Match[str]) -> str:
        """Vendor one url() reference, leaving imports and data URLs as they are."""
        quote: str = match.group(2)
        value: str = match.group(3)
        if match.group(1) or value.startswith("data:"):
            return match.group(0)
        target: str = urljoin(sheet_url, value)
        vendor_file(target, batch)
        return f"url({quote}{reference(sheet_url, target)}{quote})"

    return URL_RE.sub(replace, css)


def rewrite_imports(css: str, sheet_url: str, batch: Vendoring, *, follow: bool) -> str:
    """Point each @import at its stylesheet, vendoring it too when follow is set."""

    def replace(match: re.Match[str]) -> str:
        """Rewrite one @import reference."""
        quote: str = match.group(2)
        target: str = urljoin(sheet_url, match.group(3))
        if follow:
            vendor_sheet(target, batch, follow=False)
            value: str = reference(sheet_url, target)
        else:
            value = target
        return f"{match.group(1)}{quote}{value}{quote}"

    return IMPORT_RE.sub(replace, css)


def vendor_sheet(url: str, batch: Vendoring, *, follow: bool) -> None:
    """Download a stylesheet into the batch with its imports and fonts rewritten, unless it is already on disk or downloaded."""
    target: Path = vendored_path(url, batch.public)
    if _claimed(target, batch):
        return
    css: str = decode_sheet(url, batch.fetch(url))
    css = rewrite_imports(css, url, batch, follow=follow)
    css = rewrite_urls(css, url, batch)
    batch.files[target] = css.encode("utf-8")


def write_all(files: dict[Path, bytes]) -> None:
    """Write each file through a .tmp sibling renamed onto its target, so a killed run never leaves a truncated file under the real name."""
    for target, content in files.items():
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp: Path = target.with_name(target.name + ".tmp")
        tmp.write_bytes(content)
        os.replace(tmp, target)


def vendor(urls: list[str], public: Path, fetch: Callable[[str], bytes] = fetch_url) -> list[str]:
    """Vendor each stylesheet, writing nothing unless every download succeeds, and return the hrefs of the local copies, in order."""
    batch = Vendoring(public, fetch)
    for url in urls:
        vendor_sheet(url, batch, follow=True)
    write_all(batch.files)
    return [f"./vendor/{host_of(url)}/{local_name(url)}" for url in urls]
