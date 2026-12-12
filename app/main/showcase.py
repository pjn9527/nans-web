"""Page layout, visibility and initial copy for existing projects."""
from copy import deepcopy
import json
from pathlib import Path

import click

from app import db
from app.main import bp
from app.main.github_source import source_key
from app.models import Project


PROFILES = json.loads((Path(__file__).resolve().parents[1] / "content" / "projects.json").read_text(encoding="utf-8"))


def initial_page(record=None):
    record = record or {}
    modules = [{"type": kind} for kind in ("cover", "summary", "stack", "links")]
    modules.extend({"type": "feature", **deepcopy(section)} for section in record.get("sections", []))
    if record.get("credit"):
        modules.append({"type": "credit", **deepcopy(record["credit"])})
    modules.append({"type": "logs"})
    return {
        "title_en": "", "description_en": record.get("description_en", ""),
        "edition": record.get("edition", ""), "stack": list(record.get("stack", [])),
        "modules": modules
    }


@bp.app_template_global()
def project_profile(project):
    if project.page_content is not None:
        return project.page_content
    # Older records have no page JSON. Preserve their appearance until the first edit.
    record = PROFILES.get(project.slug)
    if record and record["project"]["source_link"] != project.source_link:
        record = None
    page = initial_page(record)
    if record and record["project"]["description"] != project.description:
        page["description_en"] = ""
    return page


@bp.app_template_global()
def visible(profile, kind):
    return any(m["type"] == kind and not m.get("hidden") for m in profile["modules"])


@bp.app_template_global()
def development_stage(project):
    """Publication is independent. Old projects already record completion as 100%."""
    return "completed" if project.progress == 100 else "developing"


def ordered_projects():
    return db.select(Project).order_by(Project.display_order, Project.timestamp.desc(), Project.id.desc())


def public_fields(project):
    data = project.to_dict()
    data["stage"] = development_stage(project)
    page = project_profile(project)
    if not visible(page, "cover"):
        data["image_url"] = None
    if not visible(page, "summary"):
        data["description"] = None
    if not visible(page, "links"):
        data["links"] = {"source": None, "demo": None}
    return data


def curated_draft(slug, existing):
    """Build an unsaved copy only when neither the path nor repository is in use."""
    record = PROFILES.get(slug)
    if not record:
        raise ValueError(f"未找到项目资料 {slug}")
    fields = record["project"]
    source = source_key(fields["source_link"])
    if any(path == slug or (link and source_key(link) == source) for path, link in existing):
        return None
    return Project(slug=slug, is_published=False, page_content=initial_page(record), **fields)


def add_project(slug, *, published=False):
    """Stage a new entry only. Never overwrite an existing project or its logs."""
    project = curated_draft(slug, db.session.execute(db.select(Project.slug, Project.source_link)))
    if project is None:
        return None
    project.is_published = published
    db.session.add(project)
    return project


@bp.cli.command("import-project")
@click.argument("slug")
def import_project(slug):
    """Import a curated entry into the project admin as a draft."""
    try:
        project = add_project(slug)
    except ValueError as error:
        raise click.ClickException(str(error)) from error
    if project is None:
        click.echo("已有相同路径或源仓库的项目，保留现有内容。")
        return
    db.session.commit()
    click.echo(f"已创建草稿 {project.title}")
