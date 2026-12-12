"""Image references stay inside the same transaction as their project."""
from base64 import b64decode
from binascii import Error
from uuid import uuid4

import sqlalchemy as sa
from flask import Response, abort
from flask_login import current_user
from sqlalchemy.dialects.mysql import MEDIUMBLOB

from app import db
from app.main import bp
from app.main.showcase import project_profile, visible
from app.models import Project


class ProjectImage(db.Model):
    token = db.Column(db.String(32), primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey("project.id", ondelete="CASCADE"), nullable=False, index=True)
    mime = db.Column(db.String(32), nullable=False)
    data = db.Column(db.LargeBinary().with_variant(MEDIUMBLOB(), "mysql", "mariadb"), nullable=False)


PREFIX = "/project-media/"
TYPES = {"image/png": b"\x89PNG\r\n\x1a\n", "image/jpeg": b"\xff\xd8\xff", "image/webp": b"RIFF"}


def image_fields(project, *, public=False):
    profile = project_profile(project)
    if not public or visible(profile, "cover"):
        yield project, "image_url"
    for block in profile["modules"]:
        if public and block.get("hidden"):
            continue
        if block["type"] == "screenshot":
            yield block, "src"
        elif block["type"] == "visualization" and (not public or block["url"] or block.get("document")):
            yield block, "poster"
            if not public or block["mode"] == "embed":
                yield block, "fallback"


def sync_images(project, *, preview=False):
    """Only accept existing owned references, bundled assets or new raster uploads."""
    owned = set(db.session.scalars(sa.select(ProjectImage.token).where(
        ProjectImage.project_id == project.id))) if project.id else set()
    retained = set()
    for target, key in image_fields(project):
        src = target[key] if isinstance(target, dict) else project.image_url
        if not src:
            continue
        if src.startswith(PREFIX):
            token = src[len(PREFIX):]
            if token not in owned:
                raise ValueError("图片已失效，请重新上传。")
            retained.add(token)
        elif src.startswith("data:"):
            header, _, encoded = src.partition(",")
            mime = header[5:].split(";")[0]
            if mime not in TYPES or header != f"data:{mime};base64":
                raise ValueError("请上传 PNG、JPEG 或 WebP 图片。")
            try:
                data = b64decode(encoded, validate=True)
            except (ValueError, Error) as exc:
                raise ValueError("无法读取图片。") from exc
            if (not data.startswith(TYPES[mime]) or len(data) < 16
                    or (mime == "image/webp" and data[8:12] != b"WEBP")):
                raise ValueError("图片格式与文件内容不符。")
            if len(data) > 4 * 1024 * 1024:
                raise ValueError("单张图片不能超过 4 MB。")
            if not preview:
                token = uuid4().hex
                db.session.add(ProjectImage(token=token, project_id=project.id, mime=mime, data=data))
                if isinstance(target, dict):
                    target[key] = PREFIX + token
                else:
                    project.image_url = PREFIX + token
        elif not (src.startswith("/static/") or src.startswith(("https://", "http://"))):
            raise ValueError("请选择本机图片或使用完整的图片链接。")
    if not preview and owned - retained:
        db.session.execute(sa.delete(ProjectImage).where(ProjectImage.token.in_(owned - retained)))


@bp.get(PREFIX + "<token>")
def project_media(token):
    image = db.session.get(ProjectImage, token)
    if image is None:
        abort(404)
    project = db.session.get(Project, image.project_id)
    if not project:
        abort(404)
    if not current_user.is_authenticated:
        urls = (target[key] if isinstance(target, dict) else project.image_url
                for target, key in image_fields(project, public=True))
        if not project.is_published or PREFIX + token not in urls:
            abort(404)
    return Response(image.data, mimetype=image.mime, headers={
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"
    })
