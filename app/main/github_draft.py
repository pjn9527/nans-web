"""Convert repository evidence to an editable, unsaved project. README text is never rendered as HTML."""
import base64
from collections import Counter
import html
import re
from urllib.parse import urlsplit

from app.main.github_source import inspect_public
from app.main.project_documents import MAX_HTML
from app.main.showcase import initial_page
from app.models import Project

LANGUAGES = {
    "py": "Python", "jsx": "JavaScript", "js": "JavaScript", "ts": "TypeScript", "tsx": "TypeScript",
    "java": "Java", "go": "Go", "rs": "Rust", "cpp": "C++", "c": "C", "cs": "C#", "php": "PHP",
    "kt": "Kotlin", "swift": "Swift", "rb": "Ruby", "vue": "Vue", "svelte": "Svelte",
    "html": "HTML", "css": "CSS", "r": "R", "ipynb": "Jupyter",
}
DEPENDENCIES = (
    "Flask", "FastAPI", "Django", "Streamlit", "Dash", "WeasyPrint", "Playwright", "SQLAlchemy",
    "pandas", "NumPy", "PyTorch", "Next.js", "React", "Vue", "Vite", "Svelte", "ECharts", "D3", "Tailwind CSS",
)
FEATURE = re.compile(r"功能|特性|特点|亮点|优势|能做什么|主要模块|features?|highlights?|capabilities|what it does|^why\b", re.I)
IGNORE = re.compile(r"安装|使用方法|部署|配置|依赖|环境要求|许可|致谢|贡献|注意事项|说明文件|更新日志|快速开始|^怎么用|"
                    r"install|setup|quick\s*start|usage|configuration|getting started|license|acknowledg|requirements|prerequisites", re.I)


def plain(line):
    line = re.sub(r"!\[[^]]*\]\([^)]*\)", "", line)
    line = re.sub(r"\[([^]]*)\]\([^)]*\)", r"\1", line)
    line = re.sub(r"<[^>]*>", "", line)
    line = re.sub(r"^\s*(?:>\s*)?(?:[-*+]\s+|\d+[.、)]\s+)?", "", line)
    return " ".join(html.unescape(line.replace("**", "").replace('`', "").replace("__", "")).split())


def read_copy(readme, fallback):
    title = ""
    groups = [("", [])]
    fence = None
    for line in readme.splitlines()[:1800]:
        line = line.strip()[:1500]
        if line.startswith(("```", "~~~")):
            if not fence:
                fence = line[:3]
            elif line.startswith(fence):
                fence = None
            continue
        if fence or not line or line.startswith(("|", "<!", "[!", "![")):
            continue
        heading = re.match(r"^(#{1,6})\s+(.+)", line)
        if heading:
            label = plain(heading[2]).strip("# ")
            label = re.sub(r"^[^\w]+|[^\w)\]）+#]+$", "", label)
            if not title and heading[1] == "#":
                title = label[:140]
            else:
                groups.append((label, []))
            continue
        body = plain(line)
        if body and not re.match(r"^(https?://|[-=_* ]+$|[a-z0-9.]+:\s*https?://)", body, re.I):
            groups[-1][1].append(body)
    summary = ""
    sections = []
    for heading, lines in groups:
        if not lines or IGNORE.search(heading):
            continue
        if FEATURE.search(heading):
            sections.append({"heading": [heading[:160], ""], "body": ["\n".join(lines[:8])[:1400], ""]})
        elif not summary and (not heading or re.search(r"这是什么|简介|介绍|概述|概览|关于|about|overview|introduction|description", heading, re.I)):
            summary = " ".join(lines[:2])[:360]
    description = summary or plain(str(fallback or ""))[:360]
    return title, description, sections[:3]


def stack_from(files, manifests, readme, language):
    weights = Counter()
    for name, entry in files.items():
        ext = name.rsplit(".", 1)[-1].lower()
        if ext in LANGUAGES and not name.lower().endswith((".min.js", ".min.css")):
            weights[LANGUAGES[ext]] += min(entry.file_size, 32000)
    stack = [name for name, _ in weights.most_common(4)]
    if language and language not in stack:
        stack.insert(0, language)
    evidence = "\n".join(manifests).lower()
    if re.search(r"\bsqlite3\b", evidence):
        stack.append("SQLite")
    for dep in DEPENDENCIES:
        key = {"next.js": "next", "tailwind css": "tailwindcss", "pytorch": "torch"}.get(dep.lower(), dep.lower())
        if re.search(r"(?<![\w-])" + re.escape(key) + r"(?![\w-])", evidence):
            stack.append(dep)
    if any(name.lower().split("/")[-1] == "dockerfile" for name in files):
        stack.append("Docker")
    context = readme[:12000].lower()
    for key, label in (("sqlite", "SQLite"), ("wsl 2", "WSL 2"), ("chrome extension", "Chrome Extension")):
        if key in context:
            stack.append(label)
    return list(dict.fromkeys(stack))[:12]


def candidate_link(url):
    if not isinstance(url, str) or not url.startswith("https://") or len(url) > 2048:
        return False
    try:
        parts = urlsplit(url)
        return (parts.hostname and parts.username is None and parts.port != 0
                and parts.hostname not in ("github.com", "www.github.com", "raw.githubusercontent.com")
                and not re.search(r"[\s\\\x00-\x1f\x7f]", url))
    except ValueError:
        return False


def find_pages(metadata, readme, files, archive):
    """Suggest declared sites and original single-file pages. Never run code or fabricate a chart."""
    pages, skipped = [], []
    links = [metadata.get("homepage")]
    links += re.findall(r"\[[^\]\n]{0,45}(?:演示|在线体验|看板|demo|live site|dashboard)[^\]\n]{0,30}\]\((https://[^\s)]+)\)",
                        readme[:24000], re.I)
    for url in dict.fromkeys(value for value in links if isinstance(value, str)):
        if candidate_link(url):
            key = "url:homepage" if url == metadata.get("homepage") else "url:demo:" + str(
                sum(p["github_key"].startswith("url:demo:") for p in pages))
            pages.append({"kind": "url", "label": url, "url": url, "github_key": key})
            if len(pages) >= 3:
                break
    candidates = []
    for path, entry in files.items():
        name = path.lower()
        if not name.endswith((".htm", ".html")) or len(name.split("/")[-1]) > 255:
            continue
        if re.search(r"(?:^|/)(?:tests?|fixtures?|templates?|node_modules|coverage|vendor|__tests__)/", name):
            continue
        mentioned = path in readme[:32000]
        if not mentioned and not re.search(r"(?:^|/)(?:index|dashboard|report|demo|visualization|viewer)\.html?$", name):
            continue
        candidates.append((not mentioned, not name.endswith("index.html"), name.count("/"), path))
    remaining = MAX_HTML
    for *_, path in sorted(candidates)[:6]:
        entry = files[path]
        if entry.file_size > remaining:
            skipped.append(path)
            continue
        remaining -= entry.file_size
        raw = archive.read(entry)
        try:
            body = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            skipped.append(path)
            continue
        # A multi-file app needs its deployed URL. Loading just its HTML would show a broken page.
        if ("\0" in body or not re.search(r"<(?:!doctype\s+html|html|head|body)\b", body, re.I)
                or re.search(r"""<(?:script|img|iframe|source)\b[^>]{0,1024}\bsrc\s*=\s*['"]?(?!data:|blob:)[^'"\s>]""", body, re.I)
                or re.search(r"""<link\b[^>]{0,1024}\bhref\s*=\s*['"]?(?!data:|blob:)[^'"\s>]""", body, re.I)):
            skipped.append(path)
            continue
        pages.append({"kind": "file", "label": path, "size": len(raw),
                      "document": {"name": path.split("/")[-1], "content": base64.b64encode(raw).decode("ascii")}})
    return pages, skipped


def build_draft(slug, metadata=None, readme="", manifests=None, files=None, archive=None, commit=""):
    metadata, files = metadata or {}, files or {}
    name = slug.split("/")[1]
    title, description, sections = read_copy(readme, metadata.get("description"))
    page = initial_page({"sections": sections})
    page["stack"] = stack_from(files, manifests or [], readme, metadata.get("language"))
    pages, skipped = find_pages(metadata, readme, files, archive)
    notes = []
    if not readme.strip():
        notes.append("没有读到 README，缺少的内容可以手动补充。")
    if skipped:
        notes.append("「" + skipped[0] + "」等页面不适合单文件导入，可在编辑器中粘贴部署后的网址。")
    draft = {
        "title": title or name, "description": description, "source_link": "https://github.com/" + slug,
        "slug": Project._generate_slug(name.replace(".", " ")), "page": page,
        "is_published": False, "progress": 0, "stage": "developing", "logs": [],
    }
    # Missing evidence must never look like a change to an existing project.
    evidence = [key for key, value in (("title", title), ("description", description),
                                       ("stack", files and page["stack"])) if value]
    return {"repository": slug, "draft": draft, "notes": notes, "pages": pages, "readme": readme[:4000],
            "evidence": evidence,
            "commit": commit if re.fullmatch("[a-f0-9]{40}", commit) else ""}


def import_draft(slug):
    return inspect_public(slug, build_draft)
