"""Read a public GitHub repository without cloning, executing or unpacking it on disk."""
import io
import json
import re
import stat
import time
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile
from zlib import error as ZlibError

import requests

REPO = re.compile(
    r"(?:(?:https?://)?(?:www\.)?github\.com/)?"
    r"(?P<owner>[a-z0-9][a-z0-9-]{0,38})/(?P<name>[a-z0-9_.-]{1,104})/?"
    r"(?:[?#][^\s\\]*)?", re.I | re.ASCII
)
MAX_ARCHIVE = 12 * 1024 * 1024
MAX_README = 384 * 1024
MAX_MANIFEST = 96 * 1024
MAX_FILES = 15000
MANIFESTS = {"requirements.txt", "package.json", "pyproject.toml", "manifest.json"}
_api_retry_at = 0.0


def repository(value):
    """Accept a repository root or owner/name. Never use the supplied host for HTTP."""
    match = REPO.fullmatch(value.strip()) if isinstance(value, str) and len(value) <= 500 else None
    if not match:
        raise ValueError("请粘贴 GitHub 仓库主页地址，或填写 owner/repository。")
    owner, name = match.groups()
    name = re.sub(r"(?i)\.git$", "", name)
    if owner.endswith("-") or not name.strip(".") or len(name) > 100:
        raise ValueError("GitHub 仓库名称无效。")
    return owner + "/" + name


def source_key(url):
    try:
        return "github:" + repository(url).lower()
    except ValueError:
        return url.rstrip("/")


class Unavailable(Exception):
    """The repository could not be read. A manual draft is still possible."""


class TooLarge(Unavailable):
    pass


def _get(session, url, maximum, deadline):
    global _api_retry_at
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise Unavailable()
    try:
        with session.get(url, timeout=(min(3, remaining), min(5, remaining)),
                         allow_redirects=False, stream=True) as response:
            if url.startswith("https://api.github.com/") and response.headers.get("X-RateLimit-Remaining") == "0":
                reset = response.headers.get("X-RateLimit-Reset", "")
                _api_retry_at = int(reset) if reset.isdigit() else time.time() + 120
            if response.status_code != 200:
                raise Unavailable()
            size = response.headers.get("Content-Length", "")
            if size.isdigit() and int(size) > maximum:
                raise TooLarge()
            result = bytearray()
            for chunk in response.iter_content(chunk_size=65536):
                if time.monotonic() > deadline:
                    raise Unavailable()
                if len(result) + len(chunk) > maximum:
                    raise TooLarge()
                result.extend(chunk)
            return bytes(result)
    except requests.RequestException as error:
        raise Unavailable() from error


def _files(archive):
    if len(archive.filelist) > MAX_FILES:
        raise TooLarge()
    files = {}
    for item in archive.infolist():
        path = item.filename.partition("/")[2]
        if (item.is_dir() or not path or len(path) > 400 or re.search(r"[\x00-\x1f\\]", path)
                or any(p in ("", ".", "..", "node_modules", "vendor", ".venv", "__pycache__")
                       for p in path.split("/"))
                or item.flag_bits & 1 or stat.S_ISLNK(item.external_attr >> 16)
                or item.compress_type not in (ZIP_STORED, ZIP_DEFLATED)):
            continue
        files[path] = item
    return files


def _select(archive, files):
    paths = sorted(files, key=lambda p: (p.count("/"), p.lower()))
    candidates = [p for p in paths if re.fullmatch(
        r"(?:(?:\.github|docs)/)?readme(?:[._-](?:zh[-_]?(?:cn|hans)?|en))?(?:\.(?:md|markdown|mdx|rst|txt))?", p, re.I)]
    readme = ""
    if candidates:
        with archive.open(files[candidates[0]]) as src:
            readme = src.read(MAX_README).decode("utf-8-sig", "replace")
    manifests = {}
    for path in paths:
        if len(manifests) == 8:
            break
        if (path.count("/") <= 2 and path.lower().split("/")[-1] in MANIFESTS
                and files[path].file_size <= MAX_MANIFEST):
            manifests[path] = archive.read(files[path]).decode("utf-8-sig", "replace")
    # Standard-library dependencies such as sqlite3 do not appear in requirements.txt.
    imports = set()
    python_files = [p for p in paths if p.endswith(".py") and not p.startswith(("test", "examples/"))]
    for path in python_files[:20]:
        with archive.open(files[path]) as src:
            header = src.read(12000).decode("utf-8", "ignore")
        imports.update(re.findall(r"^(?:import|from)\s+([a-zA-Z0-9_]+)", header, re.M))
    return readme, list(manifests.values()) + [" ".join(sorted(imports))]


def inspect_public(slug, build):
    """Use a consistent snapshot for the README, file list and optional offline pages."""
    slug = repository(slug)
    deadline = time.monotonic() + 15
    metadata = {}
    with requests.Session() as session:
        # Do not inherit tokens, environment proxies, or credentials from the user's netrc.
        session.trust_env = False
        session.headers.update({"User-Agent": "Jiannan-Project-Import", "Accept-Encoding": "identity"})
        if time.time() >= _api_retry_at:
            try:
                info = json.loads(_get(session, f"https://api.github.com/repos/{slug}", 256 * 1024, deadline))
                if (isinstance(info, dict) and info.get("private") is False
                        and str(info.get("full_name")).lower() == slug.lower()):
                    metadata = info
                    slug = repository(info["full_name"])
            except (Unavailable, ValueError):
                pass
        try:
            data = _get(session, f"https://codeload.github.com/{slug}/zip/HEAD", MAX_ARCHIVE, deadline)
            with ZipFile(io.BytesIO(data)) as archive:
                files = _files(archive)
                readme, manifests = _select(archive, files)
                commit = archive.comment.decode("ascii", "ignore")
                return build(slug, metadata, readme, manifests, files, archive, commit)
        except TooLarge:
            note = "源码包较大，已跳过文件扫描。"
        except (Unavailable, BadZipFile, ZlibError, EOFError, NotImplementedError):
            note = "未能读取源码包，已跳过文件扫描。"
        # A large repository can still provide useful plain text without credentials.
        readme = ""
        for filename in ("README.md", "readme.md"):
            try:
                readme = _get(session, f"https://raw.githubusercontent.com/{slug}/HEAD/{filename}",
                              MAX_README, deadline).decode("utf-8-sig", "replace")
                if readme.strip():
                    break
            except Unavailable:
                continue
        if not metadata and not readme.strip():
            raise Unavailable("暂时无法读取这个公开仓库。请检查地址或稍后重试，也可保留链接手动填写。")
        result = build(slug, metadata, readme, [], {}, None, "")
        result["notes"].insert(0, note)
        return result
