"""The site consumes one public, read-only collection, independent of its source."""
import re

from flask import abort, jsonify, render_template, url_for

from app import db
from app.main import bp
from app.models import Poem


def public_poems():
    """Use the same ordered, public fields for the homepage, reader and JSON."""
    query = (db.select(Poem.id, Poem.title, Poem.pattern, Poem.author,
                       Poem.content, Poem.translation, Poem.language)
             .where(Poem.is_published.is_(True))
             .order_by(Poem.display_order, Poem.id))
    return [dict(row, url=url_for("main.poetry", poem_id=row["id"]))
            for row in db.session.execute(query).mappings()]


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
        first = re.split(r"(?<=[。？！])|\n", poem["content"].strip(), maxsplit=1)[0]
        limit = 60 if poem["language"] == "en" else 26
        poem["excerpt"] = first if len(first) <= limit else first[:limit - 1] + "…"
    return selected


def signature(poems):
    if not poems:
        return ""
    if poems[0]["language"] == "en":
        return poems[0]["content"].strip().split("\n")[-1]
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
