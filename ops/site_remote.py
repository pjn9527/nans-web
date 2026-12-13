"""Ubuntu half of deploy_site.py. Invoked only by an explicit SSH operation."""
import base64
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import socket
import ssl
import subprocess
import sys
import time
import zlib

WEB = Path("/var/www/nans-web")
CONF = WEB / "nginx/flask.conf"
INSIDE = "/etc/nginx/conf.d/default.conf"
STATE = Path.home() / ".local/state/nans-site"
NGINX = "my-nginx"
LEGACY = "my-backend"
MARKET = "tv_cme_bridge"
HTTPS_ADDRESS = "127.0.0.1"
OWNER = "site.nans.revision"
HEAD = "e9b732df914c"
DOCKER = ["docker"]
DEFAULT = b"proxy_pass http://flask-app:5000;"
NAME = r"nans-site-[0-9a-f]{12}-[0-9a-f]{8}"
MANAGED = re.compile(rb"client_max_body_size 24m;\n        proxy_pass http://(" + NAME.encode() + rb"):5000;")


class Stop(Exception):
    pass


def check(test, reason):
    if not test:
        raise Stop(reason)


def log(line):
    print(line, flush=True)


def execute(cmd, data=b"", timeout=30):
    return subprocess.run(cmd, input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)


def docker(*args, data=b"", timeout=30):
    result = execute(DOCKER + list(args), data, timeout)
    # Never print command arguments, application output, environment, URLs or database content.
    check(not result.returncode, "Docker " + args[0] + " failed")
    return result.stdout


def inspect(name):
    return json.loads(docker("inspect", "--type", "container", name))[0]


def fingerprint():
    result = {}
    for name in (NGINX, MARKET, LEGACY):
        item = inspect(name)
        check(item["State"]["Running"], name + " is not running")
        result[name] = (item["Id"], item["State"]["StartedAt"])
    return result


def mounts(item):
    return {m["Destination"]: m["Source"] for m in item["Mounts"] if m["Type"] == "bind"}


def layout():
    web, nginx = inspect(LEGACY), inspect(NGINX)
    check(mounts(nginx).get(INSIDE) == str(CONF), "Unknown Nginx mount")
    check(mounts(web).get("/app") == str(WEB) and mounts(web).get("/app/app.db") == str(WEB / "app.db"),
          "Original site volume layout changed")
    shared = set(web["NetworkSettings"]["Networks"]) & set(nginx["NetworkSettings"]["Networks"])
    shared -= {"bridge", "host", "none"}
    check(len(shared) == 1, "Expected exactly one shared Compose network")
    network = shared.pop()
    check(json.loads(docker("network", "inspect", network))[0]["Driver"] == "bridge",
          "Expected Docker bridge network")
    return network


def config():
    check(CONF.is_file() and CONF.resolve() == CONF, "Unexpected Nginx path")
    raw = CONF.read_bytes()
    check(raw == docker("exec", NGINX, "cat", INSIDE), "Nginx mount differs from file")
    return raw


def directive(name):
    if name == LEGACY:
        return DEFAULT
    check(re.fullmatch(NAME, name), "Unknown website target")
    return b"client_max_body_size 24m;\n        proxy_pass http://" + name.encode("ascii") + b":5000;"


def target(raw, baseline, weekend):
    """Only permit a known website upstream and the exact optional weekend include."""
    check(baseline.count(DEFAULT) == 1 and weekend, "Invalid reference configuration")
    normalized = raw
    if weekend in raw:
        marker = re.search(rb"(?m)^[ \t]*location\s+/tv-webhook\s*\{", baseline)
        check(marker and raw.count(weekend) == 1, "Unexpected temporary route")
        baseline = baseline[:marker.start()] + weekend + baseline[marker.start():]
    matches = MANAGED.findall(raw)
    name = LEGACY
    if matches:
        check(len(matches) == 1, "Multiple website upstreams")
        name = matches[0].decode("ascii")
        normalized = raw.replace(directive(name), DEFAULT, 1)
    check(normalized == baseline, "Nginx drift detected. Review locally before switching")
    return name


def routed(raw, before, after):
    old = directive(before)
    check(raw.count(old) == 1, "Website upstream changed")
    return raw.replace(old, directive(after), 1)


# The configuration is a Docker single-file bind. A rename would leave Nginx on the old inode.
WRITER = r"""
import os, fcntl, hashlib, sys, stat
data = sys.stdin.buffer.read()
if not 1 <= len(data) <= 1024*1024: sys.exit(1)
with os.fdopen(os.open('/var/www/nans-web/nginx/flask.conf', os.O_RDWR|os.O_NOFOLLOW),'r+b',buffering=0) as f:
    fcntl.flock(f, fcntl.LOCK_EX|fcntl.LOCK_NB)
    old = f.read()
    if not stat.S_ISREG(os.fstat(f.fileno()).st_mode) or hashlib.sha256(old).hexdigest() != sys.argv[1]:
        sys.exit(2)
    def put(buf):
        f.seek(0)
        if f.write(buf) != len(buf): raise OSError('short write')
        f.truncate(len(buf))
        os.fsync(f.fileno())
    try: put(data)
    except BaseException:
        put(old)
        raise
"""


def write_config(old, new):
    args = ["/usr/bin/python3", "-IBS", "-c", WRITER, hashlib.sha256(old).hexdigest()]
    if not os.access(CONF, os.W_OK):
        args = ["sudo", "-n"] + args
    check(not execute(args, new).returncode, "Configuration changed or not writable")


def reload_config(expected):
    check(config() == expected, "Nginx configuration changed concurrently")
    docker("exec", NGINX, "nginx", "-t")
    docker("exec", NGINX, "nginx", "-s", "reload")


def switch(before, after, verify, verify_old):
    try:
        write_config(before, after)
        reload_config(after)
        verify()
    except BaseException:
        observed = config()
        if observed == after:
            write_config(after, before)
            reload_config(before)
            verify_old()
            log("RESTORED previous website verified")
        elif observed != before:
            raise Stop("Concurrent configuration change. Refused to overwrite it. Check status")
        raise


def request(host, path):
    """Test local port 443 with the real hostname, SNI and certificate verification."""
    conn = http.client.HTTPSConnection(host, 443, timeout=4, context=ssl.create_default_context())
    conn._create_connection = lambda *a, **kw: socket.create_connection((HTTPS_ADDRESS, 443), 4)
    try:
        conn.request("GET", path, headers={"Connection": "close"})
        response = conn.getresponse()
        body = response.read(8 * 1024**2)
        return response.status, response.getheader("X-Nans-Release", ""), body
    finally:
        conn.close()


def wait_until(probe, reason):
    for _ in range(12):
        try:
            if probe():
                return
        except (OSError, http.client.HTTPException, ValueError, Stop):
            pass
        time.sleep(0.6)
    raise Stop(reason)


def verify_https(version):
    def ready():
        for path in ("/", "/api/projects", "/static/css/jiannan.css") if version else ("/", "/api/projects"):
            code, release, body = request("panjiannan.site", path)
            if code != 200 or not body or release != version:
                return False
            if path == "/api/projects" and not isinstance(json.loads(body), list):
                return False
        return True
    wait_until(ready, "HTTPS website verification failed")


# Read only a coarse database identity, release, and an in-memory comparison of the session key.
# Neither the key nor its fingerprint crosses the SSH connection.
PROBE = r"""
from config import Config
import hashlib, json, os, posixpath, re, sqlite3
from sqlalchemy.engine import make_url
uri = Config.SQLALCHEMY_DATABASE_URI
state = {"type": "other", "version":"unknown", "drafts":False, "hidden":False}
path = ""
if uri.startswith("sqlite:///"):
    url = make_url(uri)
    if url.database and not set(url.query) - {"timeout", "check_same_thread"} and ".." not in url.database.split("/"):
        # Flask-SQLAlchemy 3 resolves relative SQLite files inside the app's instance directory.
        path = posixpath.normpath(posixpath.join("/app/instance", url.database))
if re.fullmatch(r"/(?:app|state)/(?:app\.db|instance/[A-Za-z0-9_-][A-Za-z0-9_.-]*\.(?:db|sqlite3?))", path):
    file = os.stat(path)
    conn = sqlite3.connect("file:" + path + "?mode=ro", uri=True)
    total, published = conn.execute("SELECT count(*), count(CASE WHEN is_published IS 1 THEN 1 END) FROM project").fetchone()
    state.update(type="sqlite", path=path, identity=[file.st_dev, file.st_ino],
                 version=conn.execute("SELECT version_num FROM alembic_version").fetchone()[0],
                 published=published, drafts=total-published)
    if "page_content" in {r[1] for r in conn.execute("PRAGMA table_info(project)")}:
        state["hidden"] = any(block.get("hidden") and block["type"] in ("cover","links","summary","logs")
                              for (page,) in conn.execute("SELECT page_content FROM project WHERE page_content IS NOT NULL")
                              for block in (json.loads(page) or {}).get("modules", []))
    conn.close()
key = Config.SECRET_KEY
state["secret"] = hashlib.sha256(key.encode()).hexdigest() if key and key!="u will never guess" else ""
print(json.dumps(state))
"""


def database(name):
    data = json.loads(docker("exec", "-i", name, "python", "-B", "-", data=PROBE.encode()))
    check(data["type"] in ("sqlite", "other") and re.fullmatch(r"[a-z0-9]{1,20}", data["version"]),
          "Unexpected database report")
    if data["type"] == "sqlite":
        prefix = "/app/" if name == LEGACY else "/state/"
        relative = data["path"].removeprefix(prefix)
        check(data["path"].startswith(prefix) and re.fullmatch(
            r"app\.db|instance/[A-Za-z0-9_-][A-Za-z0-9_.-]*\.(?:db|sqlite3?)", relative), "Unexpected database location")
        path = WEB / relative
        check(path.resolve() == path and path.is_file(), "Missing or linked website database")
        file = path.stat()
        check(data["identity"] == [file.st_dev, file.st_ino], "Database mount differs from host file")
        data["relative"] = relative
    return data


# Only "status" uses this fallback. A diagnostic match is never a migration target.
# Run inside the existing backend, without constructing the Flask app or sending
# the URL, a filesystem path, SQL errors or application records back to the operator.
DIAGNOSTIC = r"""
import json, os, posixpath, re, sqlite3
from contextlib import closing
from urllib.parse import quote
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

in_environment = bool(os.environ.get("DATABASE_URL"))
from config import Config

state = dict(type="other", version="unknown", driver="other", location="unknown", read="unsupported",
             source="environment" if in_environment else "dotenv" if os.environ.get("DATABASE_URL") else "default")

def summarize(query):
    state["read"] = "project-check-failed"
    total, published = query("SELECT count(*), count(CASE WHEN is_published=1 THEN 1 END) FROM project").fetchone()
    state.update(published=published, drafts=total-published, read="schema-check-failed")
    rows = query("SELECT version_num FROM alembic_version LIMIT 2").fetchall()
    if len(rows) == 1 and re.fullmatch(r"[0-9a-f]{12}", rows[0][0] or ""):
        state.update(version=rows[0][0], read="ok")
    else:
        state["read"] = "unrecognized-schema"

def sqlite_status(url):
    name = url.database
    if not name or name == ":memory:" or url.query.get("mode") == "memory":
        state["location"] = "memory"
        return
    if url.host or url.username or url.password or url.port or "uri" in url.query:
        state["location"] = "custom"
        return
    # This project's Flask-SQLAlchemy 3.x resolves relative files under instance/.
    path = posixpath.normpath(posixpath.join("/app/instance", name))
    directory = posixpath.dirname(path)
    state["location"] = {"/app":"root", "/app/instance":"instance"}.get(directory, "custom")
    if directory not in ("/app", "/app/instance") or not path.endswith((".sqlite", ".sqlite3", ".db")):
        return
    state["read"] = "file-check-failed"
    if not os.path.isfile(path) or os.path.realpath(path) != path:
        return
    with closing(sqlite3.connect("file:" + quote(path) + "?mode=ro", uri=True, timeout=4)) as conn:
        summarize(conn.execute)

def mysql_status(url):
    state["location"] = "server"
    # Do not load plugins or run initialization commands supplied in the URL.
    allowed = {"charset", "ssl_ca", "ssl_cert", "ssl_key", "ssl_capath", "ssl_cipher",
               "ssl_check_hostname", "connect_timeout", "read_timeout", "write_timeout", "unix_socket"}
    if set(url.query) - allowed:
        state["read"] = "custom-options"
        return
    state["read"] = "connection-failed"
    engine = create_engine(url, connect_args=dict(connect_timeout=4, read_timeout=5, write_timeout=5))
    try:
        with engine.connect() as conn:
            query = conn.exec_driver_sql
            state["read"] = "readonly-unavailable"
            query("START TRANSACTION READ ONLY")
            try:
                version, packet = query("SELECT VERSION(), @@max_allowed_packet").fetchone()
                if "mariadb" in version.lower():
                    state["type"] = "mariadb"
                prefix = re.match(r"[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}", version)
                if prefix and type(packet) is int:
                    state.update(server=prefix[0], packet=packet)
                summarize(query)
            finally:
                conn.rollback()
    finally:
        engine.dispose()

try:
    url = make_url(Config.SQLALCHEMY_DATABASE_URI)
    dialect, _, driver = url.drivername.partition("+")
    if dialect in ("mysql", "mariadb", "sqlite", "postgresql"):
        state["type"] = dialect
        state["driver"] = driver if driver in ("pymysql", "mysqldb", "pysqlite", "psycopg", "psycopg2") else (
            "other" if driver else "default")
    if url.drivername in ("sqlite", "sqlite+pysqlite"):
        sqlite_status(url)
    elif url.drivername in ("mysql+pymysql", "mariadb+pymysql", "mysql", "mysql+mysqldb"):
        mysql_status(url)
except Exception:
    # Connector exceptions may include credentials, SQL, addresses or filenames.
    if state["type"] == "other":
        state["read"] = "invalid-config"
print(json.dumps(state))
"""


def diagnose_database(name):
    info = json.loads(docker("exec", "-i", name, "python", "-B", "-", data=DIAGNOSTIC.encode()))
    check(info["type"] in ("other", "sqlite", "mysql", "mariadb", "postgresql")
          and re.fullmatch(r"unknown|[0-9a-f]{12}", info["version"])
          and info["driver"] in ("default", "other", "pymysql", "mysqldb", "pysqlite", "psycopg", "psycopg2")
          and info["source"] in ("environment", "dotenv", "default")
          and info["location"] in ("unknown", "root", "instance", "memory", "server", "custom")
          and info["read"] in ("ok", "unsupported", "project-check-failed", "schema-check-failed",
                               "unrecognized-schema", "file-check-failed", "custom-options", "connection-failed",
                               "readonly-unavailable", "invalid-config"), "Unexpected database diagnostic")
    return info


HEALTH = r"""
from urllib.request import build_opener, ProxyHandler
import json,sys
http=build_opener(ProxyHandler({}))
for path in ('/', '/api/projects', '/auth/login'):
    with http.open("http://127.0.0.1:5000"+path,timeout=3) as r:
        body = r.read()
        if r.status != 200 or not body or r.headers.get('X-Nans-Release','') != sys.argv[1]: sys.exit(1)
        if path == '/api/projects' and not isinstance(json.loads(body),list): sys.exit(2)
"""


def container_ready(name, version):
    def ready():
        docker("exec", "-i", name, "python", "-IBS", "-", version, data=HEALTH.encode(), timeout=12)
        return True
    wait_until(ready, "Container HTTP check failed")


def release(name, network, *, records_only=False):
    if name == LEGACY:
        return {"revision": "", "previous": None}
    check(re.fullmatch(NAME, name), "Unknown release name")
    record = STATE / name / "manifest.json"
    check(record.resolve() == record and record.is_file(), "Release manifest missing")
    meta = json.loads(record.read_bytes())
    if records_only:
        check(re.fullmatch("[a-f0-9]{40}", meta["revision"]) and name.startswith("nans-site-" + meta["revision"][:12]),
              "Unexpected release manifest")
        return meta
    info = inspect(name)
    check(re.fullmatch("[a-f0-9]{40}", meta["revision"]) and name.startswith("nans-site-" + meta["revision"][:12])
          and info["Id"] == meta["id"] and info["Image"] == meta["image"]
          and (info["Config"]["Labels"] or {}).get(OWNER) == meta["revision"]
          and mounts(info).get("/state") == str(WEB) and network in info["NetworkSettings"]["Networks"],
          "Release identity or volume changed")
    return meta


def job(image, command, *, folder=None, writable=False):
    args = ["run", "--rm", "--pull=never", "--network", "none", "--cap-drop=ALL",
            "--security-opt", "no-new-privileges", "--entrypoint", "python"]
    if folder:
        args += ["--mount", f"type=bind,src={folder},dst=/snapshots",
                 "--user", f"{os.getuid()}:{os.getgid()}"]
    if writable or folder:
        args += ["--mount", f"type=bind,src={WEB},dst=/state" + ("" if writable else ",readonly")]
    if writable:
        args += ["--cap-add", "DAC_OVERRIDE"]
    return docker(*args, image, "-IB", "ops/verify_site.py", *command, timeout=240).strip()


def build(revision, payload):
    image = docker("build", "-q", "--label", OWNER + "=" + revision, "-", data=payload, timeout=900).decode().strip()
    check(re.fullmatch(r"sha256:[a-f0-9]{64}", image), "Docker did not return an immutable image ID")
    check(b"SITE_OK " in job(image, ["ci"]), "Image smoke test failed")
    return image


def canary(image, revision, folder):
    # Exercise real Gunicorn/config.py against the upgraded copy. Never attach the site
    # network, /state, production secrets or a public port to this temporary container.
    cid = docker("run", "-d", "--rm", "--network", "none", "--pull=never",
                 "--mount", f"type=bind,src={folder / 'rehearsal.sqlite3'},dst=/app/rehearsal.sqlite3",
                 "--env", "DATABASE_URL=sqlite:////app/rehearsal.sqlite3",
                 "--env", "NANS_SITE_REVISION=" + revision, "--entrypoint", "gunicorn",
                 image, "--bind", "127.0.0.1:5000", "microblog:app").decode().strip()
    check(re.fullmatch("[a-f0-9]{64}", cid), "Unexpected canary ID")
    try:
        container_ready(cid, revision)
    finally:
        docker("stop", "-t", "5", cid)


def start(name, network, image, revision, relative):
    # Retain the same relative path under /state, including SQLite journals.
    cid = docker("run", "-d", "--name", name, "--pull=never", "--network", network,
                 "--label", OWNER + "=" + revision, "--restart", "unless-stopped",
                 "--security-opt", "no-new-privileges", "--env-file", str(WEB / ".env"),
                 "--env", "DATABASE_URL=sqlite:////state/" + relative, "--env", "NANS_SITE_REVISION=" + revision,
                 "--mount", f"type=bind,src={WEB},dst=/state", "--entrypoint", "gunicorn",
                 image, "--bind", "0.0.0.0:5000", "--threads", "4", "--timeout", "60",
                 "--error-logfile", "-", "microblog:app").decode().strip()
    check(re.fullmatch("[a-f0-9]{64}", cid), "Unexpected candidate ID")
    return cid


def clean_failed(name, cid, original):
    # An interrupted switch might already be serving requests. Never remove a possible live backend.
    if config() != original:
        return
    item = inspect(cid)
    if (item["Id"] == cid and item["Name"] == "/" + name and
            (item["Config"]["Labels"] or {}).get(OWNER) and re.fullmatch(NAME, name)):
        docker("rm", "-f", cid)


def replace_site(raw, old, new, network, before, inputs, *, rollback=False):
    baseline, weekend = inputs
    wanted = routed(raw, old, new)
    check(target(wanted, baseline, weekend) == new, "Unrecognized Nginx delta")
    old_meta, new_meta = release(old, network, records_only=rollback), release(new, network)
    check(config() == raw and fingerprint() == before, "Shared services changed while staging")
    container_ready(new, new_meta["revision"])

    def verify(name, meta, expected):
        verify_https(meta["revision"])
        check(config() == expected and fingerprint() == before, "Route or shared service changed")
        check(release(name, network) == meta, "Website container changed during switchover")

    switch(raw, wanted, lambda: verify(new, new_meta, wanted), lambda: verify(old, old_meta, raw))


def rollout(action, revision, payload, migrate, baseline, weekend):
    network = layout()
    before = fingerprint()
    raw = config()
    old = target(raw, baseline, weekend)
    active = release(old, network, records_only=(action == "rollback"))
    # Query the original runtime without loading any credentials on the operator's computer.
    db = database(LEGACY)
    diagnostic = action == "status" and db["type"] == "other"
    if diagnostic:
        db = diagnose_database(LEGACY)
    log("SITE active={} previous={} database={} schema={} weekend={}".format(
        active["revision"] or "legacy", active["previous"] or "none", db["type"], db["version"],
        "preserved" if weekend in raw else "absent"))
    if action != "rollback":
        docker("exec", NGINX, "nginx", "-t")
    if action == "status":
        if diagnostic:
            log("DB driver={driver} source={source} location={location} read={read} release=blocked".format(**db))
            if ("server" in db and re.fullmatch(r"[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}", db["server"])
                    and type(db.get("packet")) is int):
                log("DB server={} max_packet_bytes={}".format(db["server"], db["packet"]))
        elif db["type"] == "sqlite":
            location = "instance" if db["relative"].startswith("instance/") else "root"
            log("DB location={} read=ok mount=verified".format(location))
        if "published" in db:
            check(all(type(db[k]) is int and db[k] >= 0 for k in ("published", "drafts")),
                  "Unexpected project counts")
            log("CONTENT published={} drafts={}".format(db["published"], db["drafts"]))
        verify_https(active["revision"])
        log("STATUS_OK TLS, web API, Nginx and shared services")
        return
    check(db["type"] == "sqlite" and db["secret"], "Expected known SQLite database and configured SECRET_KEY")
    if action == "rollback":
        previous = active["previous"]
        check(previous and previous != old, "No previous release")
        check(previous != LEGACY or not (db["drafts"] or db.get("hidden")),
              "Legacy API would expose drafts or hidden content; rollback blocked")
        meta = release(previous, network)
        prior = database(previous)
        check(prior.get("identity") == db["identity"] and prior["secret"] == db["secret"],
              "Previous database or session key differs")
        replace_site(raw, old, previous, network, before, (baseline, weekend), rollback=True)
        log("ROLLBACK_OK website=" + (meta["revision"] or "legacy") + " database=unchanged")
        return
    verify_https(active["revision"])
    if active["revision"] == revision and action == "publish":
        log("ALREADY_LIVE " + revision)
        return
    check(db["version"] in ("a32e975c3d2e", "b738d42ecf91", "c15f4b928aa3", "d8e2a604b731", HEAD),
          "Unreviewed production schema")
    check(action == "stage" or db["version"] == HEAD or migrate,
          "Schema upgrade required. Inspect stage first, then use publish --migrate")
    relative = db["relative"]
    for name in (".env", relative):
        path = WEB / name
        check(path.is_file() and path.resolve() == path, "Unexpected site state path")
    name = "nans-site-" + revision[:12] + "-" + secrets.token_hex(4)
    folder = STATE / name
    folder.mkdir(mode=0o700)
    log("BUILD " + revision)
    image = build(revision, payload)
    check(job(image, ["rehearse", relative], folder=folder).decode() == db["version"], "Snapshot/rehearsal mismatch")
    canary(image, revision, folder)
    log("REHEARSAL_OK snapshot=" + name + "/before.sqlite3 target=" + HEAD)
    check(config() == raw and fingerprint() == before, "Cloud state changed during staging")
    if action == "stage":
        log("STAGE_OK live database and website route unchanged")
        return
    if db["version"] != HEAD:
        check(migrate, "Explicit migration required")
        check(database(LEGACY).get("identity") == db["identity"], "Database changed during rehearsal")
        check(job(image, ["migrate", db["version"], relative], writable=True).decode() == HEAD, "Database upgrade failed")
        check(database(LEGACY)["version"] == HEAD, "Database upgrade not confirmed")
        log("MIGRATED " + HEAD + " (additive, no automatic downgrade)")
    cid = start(name, network, image, revision, relative)
    try:
        meta = dict(id=cid, image=image, revision=revision, previous=old)
        with (folder / "manifest.json").open("x", encoding="ascii") as f:
            json.dump(meta, f)
            f.flush()
            os.fsync(f.fileno())
        check(release(name, network) == meta, "Candidate verification failed")
        container_ready(name, revision)
        live = database(name)
        check(live.get("identity") == db["identity"] and live["secret"] == db["secret"]
              and live["version"] == HEAD, "Candidate settings mismatch")
    except BaseException:
        clean_failed(name, cid, raw)
        raise
    # Once a reload has been attempted keep both targets, even if the SSH client disconnects.
    replace_site(raw, old, name, network, before, (baseline, weekend))
    log("PUBLISHED " + revision + " previous=" + old)


def run_remote(settings, packed):
    import fcntl
    import signal
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    os.umask(0o077)
    try:
        action, revision, checksum, migrate, baseline, weekend = settings
        payload = zlib.decompress(base64.b64decode(packed, validate=True))
        check(action in ("status", "stage", "publish", "rollback") and (action == "publish" or not migrate),
              "Unsupported operation")
        check(hashlib.sha256(payload).hexdigest() == checksum, "Build package checksum differs")
        if action in ("stage", "publish"):
            check(payload and re.fullmatch("[a-f0-9]{40}", revision), "Missing release version")
        check(os.getuid() != 0, "Use the normal SSH account")
        if execute(["docker", "info", "-f", "{{.ServerVersion}}"]).returncode:
            DOCKER[:] = ["sudo", "-n", "docker"]
        if action != "status":
            STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
            check(STATE.resolve() == STATE and STATE.stat().st_uid == os.getuid()
                  and not STATE.stat().st_mode & 0o077, "Unsafe release directory")
            lock = os.open(STATE / "deploy.lock", os.O_NOFOLLOW | os.O_RDWR | os.O_CREAT, 0o600)
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        rollout(action, revision, payload, migrate, baseline, weekend)
    except Stop as exc:
        sys.exit("STOP " + str(exc))
    except Exception as exc:
        sys.exit("STOP " + type(exc).__name__ + ". Check status before retrying.")
