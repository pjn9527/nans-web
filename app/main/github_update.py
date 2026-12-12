"""Compare the live editor with a GitHub snapshot. Only a normal project save records acceptance."""
from base64 import b64decode
from hashlib import sha256
import json

from flask import current_app
from itsdangerous import BadData, URLSafeSerializer

from app import db
from app.main.github_source import source_key
from app.main.project_documents import ProjectDocument, decode_html

FIELDS = {"title": "项目名称", "description": "简介", "stack": "技术栈"}


def digest(value):
    if not isinstance(value, bytes):
        value = json.dumps(value, ensure_ascii=False, sort_keys=True).encode()
    return sha256(value).hexdigest()


def signer():
    # Carry only fingerprints through the editor. Never cache public source files in a session.
    return URLSafeSerializer(current_app.secret_key, salt="project-github-v1")


def snapshot(result, project_id=None, revision=None):
    """Tag original modules independently of their display order and user-editable labels."""
    draft = result["draft"]
    values = {"title": draft["title"], "description": draft["description"], "stack": draft["page"]["stack"]}
    hashes = {key: digest(values[key]) for key in result["evidence"]}
    for block in draft["page"]["modules"]:
        if block["type"] != "feature":
            continue
        name = digest(block["heading"][0].casefold())[:24]
        key = "feature:" + name
        while key in hashes:
            key += "+"
        block["github_key"] = key
        hashes[key] = digest(block["body"][0])
    for item in result["pages"]:
        if item["kind"] == "file":
            key = "file:" + item["label"]
            hashes[key] = digest(b64decode(item["document"]["content"]))
        else:
            key = item["github_key"]
            hashes[key] = digest(item["url"])
        item["github_key"] = key
    draft["github_snapshot"] = signer().dumps({
        "id": project_id, "revision": revision, "source": source_key(draft["source_link"]), "hashes": hashes
    })
    return hashes


def keep_history(data, draft, existing):
    """Trust only accepted fields from this project/revision. Ignore client-supplied history."""
    source = source_key(draft.source_link or "")
    if not source.startswith("github:") or (existing and source != source_key(existing.source_link or "")):
        return
    previous = (existing.page_content or {}).get("_github", {}) if existing else {}
    history = dict(previous)
    token = data.get("github_snapshot")
    if token:
        try:
            info = signer().loads(token) if isinstance(token, str) and len(token) <= 16000 else None
        except BadData:
            info = None
        if not info or info["id"] != (existing.id if existing else None) or info["revision"] != data.get("revision"):
            raise ValueError("仓库比对已失效，请重新读取。")
        if info["source"] != source:
            if not existing:  # An imported draft can be reassigned before its first save.
                return
            raise ValueError("源仓库已更改，请重新比对。")
        hashes = info["hashes"]
        selected = data.get("github_selected") if existing else list(hashes)
        if not isinstance(selected, list) or any(not isinstance(k, str) or k not in hashes for k in selected):
            raise ValueError("请选择本次比对中的更新项。")
        history.update({k: hashes[k] for k in selected})
    # A manually inserted module cannot acquire another module's history just by moving.
    linked = set()
    for raw, block in zip(data["page"]["modules"], draft.page_content["modules"]):
        key = raw.get("github_key")
        if not isinstance(key, str) or key not in history or key in linked:
            continue
        if block["type"] == "feature" and key.startswith("feature:"):
            block["github_key"] = key
        elif block["type"] == "visualization" and (
                (key.startswith("file:") and block["document"]) or (key.startswith("url:") and block["url"])):
            block["github_key"] = key
        else:
            continue
        linked.add(key)
    # Keep a removed module's previous fingerprint so unchanged content isn't suggested again.
    if not existing:
        history = {k: v for k, v in history.items() if k in FIELDS or k in linked}
    if history:
        draft.page_content["_github"] = history


def file_state(project_id, doc):
    if doc.get("token"):
        file = db.session.scalar(db.select(ProjectDocument).filter_by(project_id=project_id, token=doc["token"]))
        if file is None:
            raise ValueError("当前项目没有此页面，请重新选择文件。")
        return file.name, file.data
    return doc["name"], decode_html(doc["content"])


def file_label(name, size, fingerprint):
    return f"{name} · {size:,} 字节 · SHA-256 {fingerprint[:12]}"


def compare(draft, revision, result):
    """Compare per field. No writes, no deletions, no remote code execution."""
    latest = result["draft"]
    remote = snapshot(result, draft.id, revision)
    history = draft.page_content.get("_github", {})
    modules = draft.page_content["modules"]
    linked = {b["github_key"]: i for i, b in enumerate(modules) if "github_key" in b}
    changes = []

    def offer(key, label, current, incoming, *, index=None, attachment=None, fingerprint=None):
        base = history.get(key)
        local = fingerprint or digest(current)
        if remote[key] in (local, base):
            return
        new_block = index is None and key not in FIELDS
        status = ("new" if new_block else "first" if not base else
                  "edited" if base != local else "incoming")
        change = {"key": key, "label": label, "current": current, "incoming": incoming,
                  "index": index, "status": status, "checked": status == "incoming" and not attachment}
        if attachment:
            change["attachment"] = attachment
        changes.append(change)

    for key, label in FIELDS.items():
        if key in remote:
            current = draft.page_content["stack"] if key == "stack" else getattr(draft, key)
            incoming = latest["page"]["stack"] if key == "stack" else latest[key]
            offer(key, label, current, incoming)

    for block in latest["page"]["modules"]:
        if block["type"] != "feature":
            continue
        key = block["github_key"]
        index = linked.get(key)
        heading = block["heading"][0]
        # Never infer ownership of hand-written sections from their position.
        if index is None and any(b["type"] == "feature" and b["body"][0] == block["body"][0] for b in modules):
            continue
        current = modules[index]["body"][0] if index is not None else ""
        offer(key, "功能介绍 · " + heading, current, block["body"][0], index=index)
        if changes and changes[-1]["key"] == key:
            changes[-1]["heading"] = heading

    pages = result["pages"]
    files = {}
    if any(p["kind"] == "file" for p in pages):
        files = {i: file_state(draft.id, b["document"]) for i, b in enumerate(modules)
                 if b["type"] == "visualization" and b.get("document")}
    for item in pages:
        key = item["github_key"]
        index = linked.get(key)
        if item["kind"] == "url":
            if any(b.get("url") == item["url"] and b["type"] == "visualization" for b in modules):
                continue
            current = modules[index]["url"] if index is not None else ""
            offer(key, "可视化网址", current, item["url"], index=index, attachment=item)
            continue
        name = item["document"]["name"]
        if index is None:
            # Older, manually attached exports are only paired on a unique matching filename.
            matches = [i for i, (filename, _) in files.items() if filename == name and "github_key" not in modules[i]]
            if len(matches) == 1 and sum(p.get("document", {}).get("name") == name for p in pages) == 1:
                index = matches[0]
        current, fingerprint = "", None
        if index is not None:
            filename, data = files[index]
            fingerprint = digest(data)
            current = file_label(filename, len(data), fingerprint)
        offer(key, "原版页面", current, file_label(item["label"], item["size"], remote[key]),
              index=index, attachment=item, fingerprint=fingerprint)
    return {"repository": result["repository"], "commit": result["commit"], "notes": result["notes"],
            "changes": changes, "github_snapshot": latest["github_snapshot"]}
