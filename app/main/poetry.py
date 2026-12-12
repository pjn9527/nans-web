"""The site consumes one public, read-only collection, independent of its source."""
import re

from flask import abort, current_app, jsonify, render_template, url_for

from app.main import bp


def public_poems():
    """Return only reader fields. The preview supplies PUBLIC_POEMS, never an upstream library."""
    result = []
    for entry in current_app.config.get("PUBLIC_POEMS", ()):
        poem = {key: entry.get(key) or "" for key in
                ("id", "title", "pattern", "author", "content", "translation")}
        poem["annotations"] = {word: note for word, note in (entry.get("annotations") or {}).items()
                               if word and note and word in poem["content"]}
        poem["url"] = url_for("main.poetry", poem_id=poem["id"])
        result.append(poem)
    return result


def reading_selection(poems):
    """Prefer different authors on the home page, filling spare slots in source order."""
    selected = []
    authors = set()
    for poem in poems:
        if poem["author"] not in authors:
            selected.append(poem)
            authors.add(poem["author"])
        if len(selected) == 3:
            break
    if len(selected) < 3:
        selected.extend([p for p in poems if p not in selected][:3 - len(selected)])
    for poem in selected:
        first = re.split(r"(?<=[。？！])", poem["content"].strip(), maxsplit=1)[0]
        poem["excerpt"] = first if len(first) <= 26 else first[:25] + "…"
    return selected


def signature(poems):
    if not poems:
        return ""
    parts = re.findall(r"[^，。；？！、\s]+[。？！]?", poems[0]["content"])
    return parts[-1] if parts else ""


@bp.get("/api/poems")
def get_poems():
    return jsonify(public_poems())


@bp.get("/poetry")
@bp.get("/poetry/<poem_id>")
def poetry(poem_id=None):
    poems = public_poems()
    current = next((p for p in poems if poem_id is None or p["id"] == poem_id), None)
    if poem_id is not None and current is None:
        abort(404)
    if current is None:
        return render_template("site/notice.html", missing=False)
    return render_template("site/poetry.html", poems=poems, current=current)
