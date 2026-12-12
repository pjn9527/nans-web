"""Store self-contained HTML exports as opaque project files, never as site templates."""
from base64 import b64decode
from binascii import Error
import re
from uuid import uuid4

import sqlalchemy as sa
from flask import Response, abort, request
from flask_login import current_user, login_required
from flask_wtf.csrf import validate_csrf
from sqlalchemy.dialects.mysql import MEDIUMBLOB
from wtforms.validators import ValidationError

from app import db
from app.main import bp
from app.main.showcase import project_profile
from app.models import Project

MAX_HTML = 8 * 1024 * 1024
MAX_POST = 12 * 1024 * 1024


class ProjectDocument(db.Model):
    __tablename__ = "project_document"
    token = db.Column(db.String(32), primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey("project.id", ondelete="CASCADE"), nullable=False, index=True)
    name = db.Column(db.String(255), nullable=False)
    data = db.Column(db.LargeBinary().with_variant(MEDIUMBLOB(), "mysql", "mariadb"), nullable=False)


def validate_document(raw):
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError("页面文件格式无效。")
    if "token" in raw:
        token = raw["token"]
        if not isinstance(token, str) or not re.fullmatch(r"[0-9a-f]{32}", token) or "content" in raw:
            raise ValueError("页面文件引用无效。")
        return {"token": token}
    name, content = raw.get("name"), raw.get("content")
    if (not isinstance(name, str) or not 1 <= len(name) <= 255
            or not name.lower().endswith((".html", ".htm")) or re.search(r"[\\/\x00-\x1f]", name)
            or not isinstance(content, str)):
        raise ValueError("请选择单个 HTML 页面。")
    return {"name": name, "content": content}


def decode_html(content):
    if len(content) > MAX_POST:
        raise ValueError("单个 HTML 页面不能超过 8 MB。")
    try:
        data = b64decode(content, validate=True)
        if len(data) > MAX_HTML:
            raise ValueError("单个 HTML 页面不能超过 8 MB。")
        source = data.decode("utf-8-sig")
    except (Error, UnicodeError) as error:
        raise ValueError("请上传 UTF-8 编码的 HTML 页面。") from error
    if "\0" in source or not re.search(r"<(?:!doctype\s+html|html|head|body)\b", source, re.I):
        raise ValueError("文件不包含完整的 HTML 页面。")
    return data


def documents(project, public=False):
    for block in project_profile(project)["modules"]:
        if block["type"] == "visualization" and block.get("document") and not (public and block.get("hidden")):
            yield block["document"]


def sync_documents(project, *, preview=False):
    owned = dict(db.session.execute(sa.select(ProjectDocument.token, ProjectDocument.name)
                 .where(ProjectDocument.project_id == project.id)).all()) if project.id else {}
    retained = set()
    for document in documents(project):
        if "token" in document:
            token = document["token"]
            if token not in owned:
                raise ValueError("当前项目没有此页面，请重新选择文件。")
            document["name"] = owned[token]
            retained.add(token)
        else:
            data = decode_html(document["content"])
            if not preview:
                document.pop("content")
                document["token"] = uuid4().hex
                db.session.add(ProjectDocument(token=document["token"], project_id=project.id,
                                               name=document["name"], data=data))
    if not preview and owned.keys() - retained:
        db.session.execute(sa.delete(ProjectDocument).where(ProjectDocument.token.in_(owned.keys() - retained)))


def isolated_page(data):
    # Enforce an opaque origin even in a separate tab. Only self-contained exports belong here.
    return Response(data, content_type="text/html; charset=utf-8", headers={
        "Content-Security-Policy": (
            "sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline' 'unsafe-eval' data: blob:; "
            "style-src 'unsafe-inline' data:; img-src data: blob:; font-src data:; media-src data: blob:; "
            "base-uri 'none'; form-action 'none'; frame-ancestors 'self'"
        ),
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "X-Robots-Tag": "noindex, nofollow",
    })


@bp.get("/project-pages/<token>")
def project_document(token):
    document = db.session.get(ProjectDocument, token)
    if not document:
        abort(404)
    project = db.session.get(Project, document.project_id)
    public = not current_user.is_authenticated
    if (not project or (public and not project.is_published)
            or not any(d.get("token") == token for d in documents(project, public))):
        abort(404)
    return isolated_page(document.data)


@bp.post("/admin/preview-document")
@login_required
def preview_document():
    """Render the pending file with the same sandbox headers, without storing a temporary copy."""
    request.max_content_length = request.max_form_memory_size = MAX_POST
    try:
        validate_csrf(request.form.get("csrf_token"))
        data = decode_html(request.form.get("content", ""))
    except (ValidationError, ValueError):
        abort(400)
    return isolated_page(data)
