"""Authenticated project editor. Preview and save use the same validation and template."""
import json
import re
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from urllib.parse import urlsplit

import sqlalchemy as sa
from flask import abort, jsonify, make_response, render_template, request
from flask_login import current_user, login_required
from flask_wtf.csrf import generate_csrf, validate_csrf
from sqlalchemy.exc import IntegrityError
from wtforms.validators import ValidationError

from app import db
from app.main import bp
from app.main.github_draft import build_draft, import_draft
from app.main.github_source import Unavailable, repository, source_key
from app.main.github_update import compare, keep_history, snapshot
from app.main.poetry import public_poems
from app.main.project_documents import ProjectDocument, sync_documents, validate_document
from app.main.project_media import PREFIX, ProjectImage, sync_images
from app.main.showcase import PROFILES, curated_draft, development_stage, initial_page, ordered_projects, project_profile
from app.models import DevLog, Project


CORE = {"cover", "summary", "stack", "links", "logs"}
EDITABLE = ("title", "description", "progress", "image_url", "demo_link", "source_link", "is_published")


def serialize(project):
    data = {key: getattr(project, key) for key in EDITABLE}
    data.update(id=project.id, slug=project.slug, stage=development_stage(project), page=project_profile(project), logs=[
        {"id": log.id, "content": log.content, "date": log.timestamp.strftime("%Y-%m-%d")}
        for log in sorted(project.logs, key=lambda log: (log.timestamp, log.id), reverse=True)
    ])
    # Counts can change while editing and are deliberately not part of a revision.
    data["revision"] = sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    return data


def project_list():
    query = ordered_projects().options(sa.orm.selectinload(Project.logs))
    projects = [serialize(p) for p in db.session.scalars(query)]
    existing = [(p["slug"], p["source_link"]) for p in projects]
    suggestions = [serialize(draft) for slug in PROFILES if (draft := curated_draft(slug, existing))]
    return {"projects": projects, "suggestions": suggestions}


@bp.app_template_global()
def editor_state():
    if not current_user.is_authenticated:
        abort(403)
    return {"csrf": generate_csrf(), "defaults": initial_page(), **project_list()}


@bp.get("/admin/project/")
@login_required
def manage_projects():
    return render_template("admin/index.html")


@bp.get("/admin/project/<slug>/preview")
@login_required
def saved_preview(slug):
    project = db.first_or_404(db.select(Project).filter_by(slug=slug))
    logs = sorted(project.logs, key=lambda log: (log.timestamp, log.id), reverse=True)
    return render_template("site/project.html", project=project, logs=logs,
                           poems=public_poems(), preview=True, standalone=True)


@bp.after_app_request
def protect_editor(response):
    if request.path.startswith("/admin/"):
        response.headers["Cache-Control"] = "private, no-store"
    return response


def text(value, label, limit=256, *, required=False):
    if not isinstance(value, str):
        if value is not None:
            raise ValueError(f"{label}格式无效。")
        value = ""
    value = value.strip()
    if required and not value:
        raise ValueError(f"请填写{label}。")
    if len(value) > limit:
        raise ValueError(f"{label}不能超过 {limit} 个字符。")
    return value


def boolean(value):
    if not isinstance(value, bool):
        raise ValueError("展示状态无效。")
    return value


def link(value, label, limit=256):
    value = text(value, label, limit)
    if not value:
        return ""
    try:
        parsed = urlsplit(value)
        if (parsed.scheme in ("http", "https") and parsed.hostname and parsed.username is None
                and parsed.port != 0 and not re.search(r"[\s\\\x00-\x1f\x7f]", value)):
            return value
    except ValueError:
        pass
    raise ValueError(f"{label}请使用完整的 http 或 https 网址。")


def image_source(value):
    if isinstance(value, str) and value.startswith("data:"):
        return value
    value = text(value, "图片地址")
    if value.startswith(("/static/", PREFIX)) and not re.search(r"\\|\.\.", value):
        return value
    return link(value, "图片地址")


def pair(value, label, limit):
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError(f"{label}需要中英文两个字段。")
    return [text(item, label, limit) for item in value]


def visualization(raw):
    mode = raw.get("mode", "embed")
    if mode not in ("embed", "external"):
        raise ValueError("请选择内嵌或独立打开。")
    height = raw.get("height", 520)
    if type(height) is not int or not 240 <= height <= 1440:
        raise ValueError("看板高度需为 240 到 1440 之间的整数。")
    url = link(raw.get("url"), "应用地址", 2048)
    document = validate_document(raw.get("document"))
    if url and document:
        raise ValueError("每个可视化模块只能使用一个页面来源。")
    parsed = urlsplit(url)
    if mode == "embed" and parsed.scheme == "http" and parsed.hostname not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("内嵌请使用 HTTPS 或本机地址。普通 HTTP 应用可选独立打开。")
    return {
        "heading": pair(raw.get("heading", ["", ""]), "可视化标题", 160),
        "url": url, "document": document, "mode": mode, "height": height,
        "fullscreen": boolean(raw.get("fullscreen", True)),
        "embed_param": boolean(raw.get("embed_param", False)),
        "wait_ready": False if document else boolean(raw.get("wait_ready", False)),
        "poster": image_source(raw.get("poster")),
        "fallback": image_source(raw.get("fallback")),
    }


def validate_page(page):
    if not isinstance(page, dict) or not isinstance(page.get("modules"), list):
        raise ValueError("缺少项目模块。")
    stack = page.get("stack", [])
    if not isinstance(stack, list):
        raise ValueError("技术栈格式无效。")
    result = {
        "title_en": text(page.get("title_en"), "英文名称", 140),
        "description_en": text(page.get("description_en"), "英文简介", 5000),
        "edition": text(page.get("edition"), "版本", 80),
        "stack": list(dict.fromkeys(t for value in stack if (t := text(value, "技术名称", 80)))),
        "modules": [],
    }
    required = CORE.copy()
    for raw in page["modules"]:
        if not isinstance(raw, dict) or not isinstance(raw.get("type"), str):
            raise ValueError("模块类型无效。")
        kind = raw["type"]
        module = {"type": kind, "hidden": boolean(raw.get("hidden", False))}
        if kind in required:
            required.remove(kind)
        elif kind == "feature":
            module["heading"] = pair(raw.get("heading"), "小标题", 160)
            module["body"] = pair(raw.get("body"), "功能正文", 16000)
        elif kind == "screenshot":
            module["src"] = image_source(raw.get("src"))
            module["caption"] = pair(raw.get("caption"), "图片说明", 500)
        elif kind == "visualization":
            module.update(visualization(raw))
        elif kind == "credit":
            module["name"] = text(raw.get("name"), "致谢对象")
            module["url"] = link(raw.get("url"), "致谢链接")
            module["text"] = pair(raw.get("text"), "致谢", 1000)
        else:
            raise ValueError("存在重复或未知的项目模块。")
        result["modules"].append(module)
    if required:
        raise ValueError("缺少基础模块，请先隐藏不需要的模块。")
    return result


def validate_logs(data, existing):
    rows = data.get("logs")
    if not isinstance(rows, list):
        raise ValueError("缺少日志数据。")
    remaining = {log.id: log for log in existing.logs} if existing else {}
    logs = []
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError("日志格式无效。")
        content = text(row.get("content"), "日志内容", 16000, required=True)
        key = row.get("id")
        if key is None:
            stamp = now - timedelta(microseconds=i)
        elif type(key) is int and key in remaining:
            stamp = remaining.pop(key).timestamp
        else:
            raise ValueError("日志已经变更，请刷新后重试。")
        logs.append(DevLog(id=key, content=content, timestamp=stamp))
    removed = data.get("removed_logs", [])
    if (not isinstance(removed, list) or any(type(i) is not int for i in removed)
            or set(removed) != set(remaining)):
        raise ValueError("仅可删除明确选中的日志。")
    return logs, remaining.values()


def project_for_source(url, exclude=None):
    key = source_key(url)
    query = db.select(Project.id, Project.source_link).where(Project.source_link.is_not(None))
    return next((pid for pid, link_value in db.session.execute(query)
                 if pid != exclude and source_key(link_value) == key), None)


def inspect_github(data):
    slug = repository(data.get("url"))
    source = "https://github.com/" + slug
    existing_id = project_for_source(source)
    if existing_id is not None:
        return jsonify(existing=serialize(db.session.get(Project, existing_id)))
    # Release the connection while waiting for the public host.
    db.session.remove()
    try:
        result = import_draft(slug)
        snapshot(result)
    except Unavailable as exc:
        result = build_draft(slug)
        result["unavailable"] = True
        result["notes"] = [str(exc)]
    draft = result["draft"]
    if db.session.scalar(db.select(Project.id).filter_by(slug=draft["slug"])) is not None:
        draft["slug"] = Project._generate_slug(slug.replace("/", "-").replace(".", " "))
        result["notes"].append("同名路径已占用，已在路径中加上仓库所有者。")
    return jsonify(result)


def inspect_update(data, project):
    # The remote target must always be the saved public repository. Compare against
    # the open form so even edits made moments before checking are protected.
    slug = repository(project.source_link)
    draft = validate_project(data if "page" in data else serialize(project), project)
    if source_key(draft.source_link or "") != source_key(project.source_link):
        raise ValueError("源仓库链接有修改，保存后才能从新仓库更新。")
    db.session.remove()
    try:
        result = import_draft(slug)
    except Unavailable:
        return jsonify(error="暂时无法读取公开仓库。当前编辑内容已保留，请稍后重试。"), 502
    if not result["evidence"] and not result["pages"] and not any(
            b["type"] == "feature" for b in result["draft"]["page"]["modules"]):
        return jsonify(error="未能读取可比对的内容。当前编辑内容已保留，请稍后重试。"), 502
    current = db.session.get(Project, draft.id)
    if current is None or serialize(current)["revision"] != data["revision"]:
        return jsonify(error="项目已有新修改，请刷新后重新比对。"), 409
    return jsonify(compare(draft, data["revision"], result))


def validate_project(data, existing):
    name = text(data.get("title"), "项目名称", 140, required=True)
    slug = existing.slug if existing else (text(data.get("slug"), "项目路径", 140) or Project._generate_slug(name))
    if not existing and (not slug or not re.fullmatch(r"[\w-]+", slug)):
        raise ValueError("项目路径可使用中英文、数字、下划线和短横线。")
    progress = data.get("progress")
    if type(progress) is not int or not 0 <= progress <= 100:
        raise ValueError("进度需为 0 到 100 之间的整数。")
    if "stage" in data:
        if data["stage"] not in ("developing", "completed"):
            raise ValueError("请选择开发状态。")
        if data["stage"] == "completed":
            progress = 100
        elif progress == 100:
            raise ValueError("开发中的项目进度请填写 0 到 99，或选择已完成。")
    source = link(data.get("source_link"), "源仓库链接")
    if source and (not existing or source != existing.source_link) and project_for_source(source, data.get("id")):
        raise ValueError("源仓库已关联其他项目，请编辑已有项目。")
    if not existing and db.session.scalar(db.select(Project.id).filter_by(slug=slug)) is not None:
        raise ValueError("项目路径已存在，请换一个路径。")
    draft = Project(
        title=name, slug=slug, description=text(data.get("description"), "简介", 5000),
        image_url=image_source(data.get("image_url")), progress=progress,
        demo_link=link(data.get("demo_link"), "演示链接") or None, source_link=source or None,
        page_content=validate_page(data.get("page")), is_published=boolean(data.get("is_published", False)),
        views=existing.views if existing else 0
    )
    if existing:
        draft.id = existing.id
    keep_history(data, draft, existing)
    return draft


def save_project(existing, draft, logs, removed):
    if existing is None:
        first = db.session.scalar(db.select(sa.func.min(Project.display_order)))
        existing = Project(title=draft.title, slug=draft.slug, is_published=False, display_order=(first or 0) - 1)
        db.session.add(existing)
        db.session.flush()
        draft.id = existing.id
    sync_images(draft)
    sync_documents(draft)
    for key in EDITABLE:
        setattr(existing, key, getattr(draft, key))
    existing.page_content = draft.page_content
    for log in removed:
        db.session.delete(log)
    for log in logs:
        if log.id is None:
            existing.logs.append(log)
        else:
            db.session.get(DevLog, log.id).content = log.content
    return existing


@bp.post("/admin/projects/<action>")
def edit_projects(action):
    if not current_user.is_authenticated:
        return jsonify(error="登录已过期，请重新登录。"), 401
    try:
        validate_csrf(request.headers.get("X-CSRFToken"))
    except ValidationError:
        return jsonify(error="页面凭证已过期，请重新打开后台。"), 400
    if request.content_length and request.content_length > 24 * 1024 * 1024:
        return jsonify(error="本次提交过大，请分批保存文件。"), 413
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="项目数据格式无效。"), 400
    try:
        if action == "github":
            return inspect_github(data)
        project = None
        if action == "sort":
            ids = data.get("ids")
            rows = list(db.session.scalars(ordered_projects().with_for_update()))
            before = [p.id for p in rows]
            if data.get("before") != before:
                return jsonify(error="项目列表已变化，请刷新后重新排序。"), 409
            if (not isinstance(ids, list) or any(type(i) is not int for i in ids)
                    or sorted(ids) != sorted(before)):
                raise ValueError("排序需包含全部项目，且不能重复。")
            positions = {key: i for i, key in enumerate(ids)}
            for row in rows:
                row.display_order = positions[row.id]
        else:
            if data.get("id") is not None:
                if type(data["id"]) is not int:
                    raise ValueError("项目编号无效。")
                project = db.session.scalar(db.select(Project).filter_by(id=data["id"]).with_for_update())
                if project is None:
                    return jsonify(error="项目已被删除，请刷新列表。"), 404
                if data.get("revision") != serialize(project)["revision"]:
                    return jsonify(error="项目已有新修改，请刷新后重新编辑。"), 409
            if action == "github-update" and project is not None:
                return inspect_update(data, project)
            if action in ("save", "preview"):
                draft = validate_project(data, project)
                logs, removed = validate_logs(data, project)
                if action == "preview":
                    sync_images(draft, preview=True)
                    sync_documents(draft, preview=True)
                    return make_response(render_template("site/project.html", project=draft,
                        logs=logs, poems=public_poems(), preview=True, file_csrf=generate_csrf()))
                project = save_project(project, draft, logs, removed)
            elif project is not None and action == "publish":
                project.is_published = boolean(data.get("is_published"))
            elif project is not None and action == "delete":
                if data.get("confirm") != project.title:
                    raise ValueError("请确认要删除的项目。")
                db.session.execute(sa.delete(ProjectImage).where(ProjectImage.project_id == project.id))
                db.session.execute(sa.delete(ProjectDocument).where(ProjectDocument.project_id == project.id))
                db.session.delete(project)
            else:
                return jsonify(error="找不到该操作。"), 404
        db.session.flush()
        key = project.id if project else None
        db.session.commit()
        db.session.expire_all()
        return jsonify(id=key, **project_list())
    except ValueError as exc:
        db.session.rollback()
        return jsonify(error=str(exc)), 400
    except IntegrityError:
        db.session.rollback()
        return jsonify(error="保存冲突，请检查项目路径并刷新后重试。"), 409
