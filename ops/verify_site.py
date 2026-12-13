"""Offline website verification and the reviewed, additive SQLite migration only.

Run from the release root with Python -IB. No SSH, incoming HTTP, credentials or real
content are required by 'ci'. The production controller supplies the other modes.
"""
from contextlib import closing
import hashlib
import importlib.util
import os
from pathlib import Path
import re
import secrets
import sqlite3
import sys
import tempfile

ROOT = Path.cwd()
REVISIONS = {
    "a32e975c3d2e": "44ed195a2c9b6251f578d1d4904b87c3c8461237cf97b19f0bafd52b8e64d33a",
    "b738d42ecf91": "0e4e5aa334c3d239cf055e85f1883e732e1b35ed95e252cab3308bc73df43deb",
    "c15f4b928aa3": "e979751770646eb6fe9a48866fce99aa08d3f62a9ea212fa7f156a75c701efc7",
    "d8e2a604b731": "5f5fbbc5faedfff59a3b3176424456afad9c7bafed2a95d167c82747961968c7",
    "e9b732df914c": "657be6998faa1017501d90ff235aeaea4e64be632ff99bb3941ba1cd11553e30",
}
HEAD = list(REVISIONS)[-1]


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def reviewed():
    paths = list((ROOT / "migrations/versions").glob("*.py"))
    require(len(paths) == len(REVISIONS), "Review new migrations before releasing")
    chain = []
    for version, checksum in REVISIONS.items():
        files = [p for p in paths if p.name.startswith(version + "_")]
        require(len(files) == 1, "Unexpected migration file")
        path = files[0]
        require(hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest() == checksum,
                "Reviewed migration content changed")
        spec = importlib.util.spec_from_file_location(version, path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        require(module.revision == version and module.down_revision == (chain[-1].revision if chain else None),
                "Migration chain differs")
        chain.append(module)
    return chain


def connect(path, mode="ro"):
    return sqlite3.connect(path.resolve().as_uri() + "?mode=" + mode, uri=True, timeout=8)


def site_database(relative, root=Path("/state")):
    require(re.fullmatch(r"app\.db|instance/[A-Za-z0-9_-][A-Za-z0-9_.-]*\.(?:db|sqlite3?)", relative),
            "Unexpected database location")
    path = root / relative
    require(path.resolve() == path and path.is_file(), "Missing or linked website database")
    return path


def schema(conn):
    require(conn.execute("PRAGMA quick_check").fetchall() == [("ok",)], "SQLite check failed")
    versions = conn.execute("SELECT version_num FROM alembic_version").fetchall()
    require(len(versions) == 1 and versions[0][0] in REVISIONS, "Unrecognized database version")
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    require({"user", "project", "dev_log", "reaction"} <= tables, "Unexpected website database")
    return versions[0][0]


def backup(source, target):
    require(source.is_file() and not source.is_symlink() and not target.exists(), "Unsafe snapshot paths")
    with closing(connect(source)) as live, closing(sqlite3.connect(target)) as copy:
        live.backup(copy, pages=512)
        return schema(copy)


def legacy_compatibility(state, *, install=False):
    """Old boot.sh must still recognize the schema after a host restart."""
    reviewed()
    directory = state / "migrations/versions"
    require(directory.resolve() == directory and directory.is_dir(), "Unexpected legacy migration path")
    scripts = {p.name: p for p in (ROOT / "migrations/versions").glob("*.py")}
    for dst in directory.glob("*.py"):
        require(dst.is_file() and not dst.is_symlink() and dst.name in scripts and
                dst.read_bytes().replace(b"\r\n", b"\n") == scripts[dst.name].read_bytes().replace(b"\r\n", b"\n"),
                "Unexpected live migration")
    missing = sorted(name for name in scripts if not (directory / name).exists())
    require(not any(name.startswith(next(iter(REVISIONS))) for name in missing), "Missing baseline migration")
    if install:
        for name in missing:
            # Atomic create-if-absent. Never replace a server file or expose partially written Python.
            with tempfile.NamedTemporaryFile(dir=directory, suffix=".pending", delete=False) as f:
                f.write(scripts[name].read_bytes())
                f.flush()
                os.fsync(f.fileno())
            try:
                os.chmod(f.name, 0o644)
                os.link(f.name, directory / name)
            finally:
                os.unlink(f.name)


def upgrade(path, expected, *, seed=False, compatibility=None):
    """Run only the pinned Alembic operations inside one explicit SQLite transaction."""
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    import sqlalchemy as sa

    chain = reviewed()
    engine = sa.create_engine("sqlite://", creator=lambda: connect(path, "rw"))
    try:
        with engine.connect() as connection:
            sql = connection.exec_driver_sql
            sql("BEGIN IMMEDIATE")
            if seed:
                require(expected is None and sql("SELECT count(*) FROM sqlite_master").scalar() == 0,
                        "Test setup requires an empty database")
                sql("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)")
            else:
                require(expected in REVISIONS and sql("SELECT version_num FROM alembic_version").all()
                        == [(expected,)], "Database changed since snapshot")
            with Operations.context(MigrationContext.configure(connection, opts={"transactional_ddl": True})):
                start = 0 if seed else list(REVISIONS).index(expected) + 1
                for module in chain[start:1 if seed else None]:
                    module.upgrade()
                    if seed:
                        sql("INSERT INTO alembic_version VALUES (?)", (module.revision,))
                    else:
                        sql("UPDATE alembic_version SET version_num=?", (module.revision,))
            require(sql("PRAGMA foreign_key_check").first() is None, "Invalid foreign keys")
            require(sql("PRAGMA quick_check").all() == [("ok",)], "Database verification failed")
            if compatibility:
                legacy_compatibility(compatibility, install=True)
            connection.commit()
    finally:
        engine.dispose()


def smoke(path):
    # Keep Flask away from local .env files and external email/search services.
    from types import ModuleType
    isolated = ModuleType("config")
    class Config:
        SECRET_KEY = secrets.token_hex(32)
        SQLALCHEMY_DATABASE_URI = "sqlite:///" + path.resolve().as_posix()
        TESTING = True
        MAIL_SERVER = None
    isolated.Config = Config
    sys.modules["config"] = isolated
    sys.path.insert(0, str(ROOT))
    os.environ["NANS_SITE_REVISION"] = "a" * 40
    from microblog import app
    from app import db
    with closing(connect(path)) as conn:
        require(schema(conn) == HEAD, "Did not reach reviewed schema")
        public = {r[0] for r in conn.execute("SELECT id FROM project WHERE is_published=1")}
        poems = [r[0] for r in conn.execute("SELECT id FROM poem WHERE is_published=1 ORDER BY display_order,id")]
    try:
        with app.test_client() as client:
            for url in ("/", "/auth/login", "/poetry", "/static/css/jiannan.css",
                        "/static/js/projects.js", "/static/js/github-update.js", "/static/assets/gemini-local-archiver.svg"):
                response = client.get(url)
                try:
                    require(response.status_code == 200 and response.data, "Site smoke check failed")
                    require(response.headers.get("X-Nans-Release") == "a" * 40, "Missing release marker")
                    if url == "/auth/login":
                        require(b"<code>preview</code>" not in response.data, "Local login hint in release")
                finally:
                    response.close()
            require(client.get("/admin/").status_code in (302, 303), "Admin should require authentication")
            require(client.post("/api/poetry-sync", json={}).status_code == 403, "Unsigned poetry write")
            entries = client.get("/api/poems").get_json()
            require(isinstance(entries, list) and [p["id"] for p in entries] == poems, "Public poetry mismatch")
            items = client.get("/api/projects").get_json()
            require(isinstance(items, list) and {p["id"] for p in items} == public, "Public listing mismatch")
    finally:
        with app.app_context():
            db.engine.dispose()


def rehearsal(source, folder):
    snapshot = folder / "before.sqlite3"
    version = backup(source, snapshot)
    test = folder / "rehearsal.sqlite3"
    require(backup(snapshot, test) == version, "Failed to reproduce snapshot")
    if version != HEAD:
        upgrade(test, version)
    smoke(test)
    return version


def ci():
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        old = folder / "baseline.sqlite3"
        old.touch()
        upgrade(old, None, seed=True)
        with closing(connect(old, "rw")) as conn:
            for n in (0, 1):
                conn.execute("INSERT INTO project (title,slug,is_published,timestamp,progress,views) "
                             "VALUES (?,?,?,CURRENT_TIMESTAMP,100,9)", ("sample", f"sample-{n}", n))
            conn.commit()
        os.chdir(folder)
        try:
            original = rehearsal(old, folder)
        finally:
            os.chdir(ROOT)
        with closing(connect(old)) as source, closing(connect(folder / "before.sqlite3")) as snap:
            require(schema(source) == schema(snap) == original == next(iter(REVISIONS)), "Original database changed")
            require(source.execute("SELECT sum(views) FROM project").fetchone() == (18,), "Counter changed")
        print("SITE_OK baseline=" + original + " candidate=" + HEAD + " smoke=ok original=unchanged")


if __name__ == "__main__":
    if sys.argv[1:] == ["ci"]:
        ci()
    elif len(sys.argv) == 3 and sys.argv[1] == "rehearse":
        os.umask(0o077)
        legacy_compatibility(Path("/state"))
        print(rehearsal(site_database(sys.argv[2]), Path("/snapshots")))
    elif len(sys.argv) == 4 and sys.argv[1] == "migrate" and sys.argv[2] in REVISIONS:
        upgrade(site_database(sys.argv[3]), sys.argv[2], compatibility=Path("/state"))
        print(HEAD)
    else:
        sys.exit("Usage: python -IB ops/verify_site.py ci")
