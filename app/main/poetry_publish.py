"""A single paired poetry publisher. No browser session or project write access."""
import re
import time

import click
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from flask import abort, jsonify, request
import sqlalchemy as sa

from app import db
from app.main import bp
from app.models import Poem


class PoetryPublisher(db.Model):
    __tablename__ = "poetry_publisher"
    __table_args__ = (sa.CheckConstraint("id = 1", name="ck_one_poetry_publisher"),)
    id = db.Column(db.Integer, primary_key=True)
    public_key = db.Column(db.String(64), nullable=False)
    last_stamp = db.Column(db.BigInteger, nullable=False, server_default="0")


@bp.cli.command("pair-poetry")
@click.argument("public_key")
def pair_poetry(public_key):
    """Install a public verification key from the server console only."""
    if not re.fullmatch("[a-f0-9]{64}", public_key) or int(public_key, 16) == 0:
        raise click.ClickException("Invalid poetry public key")
    current = db.session.get(PoetryPublisher, 1)
    if current is None:
        db.session.add(PoetryPublisher(id=1, public_key=public_key))
        db.session.commit()
    elif current.public_key != public_key:
        raise click.ClickException("Another poetry publisher is already paired")
    click.echo("POETRY_PAIRED")


@bp.cli.command("unpair-poetry")
def unpair_poetry():
    """Stop all future writes while leaving the reading collection untouched."""
    db.session.execute(sa.delete(PoetryPublisher))
    db.session.commit()
    click.echo("POETRY_UNPAIRED")


FIELDS = {"id": 64, "title": 512, "author": 256, "pattern": 256, "language": 2,
          "content": 150000, "translation": 150000}
POEM_ID = re.compile(r"(?:p[1-6]|v[0-9a-f]{12})")


def validate(data):
    if not isinstance(data, dict) or set(data) != {"stamp", "poems", "hidden"}:
        abort(400)
    stamp, rows, hidden = data["stamp"], data["poems"], data["hidden"]
    if type(stamp) is not int or abs(stamp - time.time_ns() // 1_000_000) > 300_000:
        abort(409)
    if not isinstance(rows, list) or not isinstance(hidden, list) or not 1 <= len(rows) + len(hidden) <= 10000:
        abort(400)
    ids = set()
    for row in rows:
        if not isinstance(row, dict) or row.keys() != FIELDS.keys():
            abort(400)
        for key, limit in FIELDS.items():
            text = row[key]
            if (not isinstance(text, str) or len(text) > limit or "\x00" in text or
                    (key not in ("translation", "pattern") and not text.strip())):
                abort(400)
        if row["language"] not in ("zh", "en") or not POEM_ID.fullmatch(row["id"]) or row["id"] in ids:
            abort(400)
        ids.add(row["id"])
    for key in hidden:
        if not isinstance(key, str) or not POEM_ID.fullmatch(key) or key in ids:
            abort(400)
        ids.add(key)
    return stamp, rows, hidden


@bp.post("/api/poetry-sync")
def publish_poems():
    signature = request.headers.get("X-Poetry-Signature", "")
    if not re.fullmatch("[a-f0-9]{128}", signature):
        abort(403)
    if request.mimetype != "application/json":
        abort(415)
    if not request.content_length or request.content_length > 4 * 1024 * 1024:
        abort(413)
    publisher = db.session.get(PoetryPublisher, 1)
    if publisher is None:
        abort(403)
    public_key = publisher.public_key
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_key)).verify(
            bytes.fromhex(signature), b"panjiannan.site/poetry/v1\n" + request.get_data())
    except (InvalidSignature, ValueError):
        abort(403)
    stamp, rows, hidden = validate(request.get_json())
    # Claim the timestamp in the same transaction as all edits. A delayed or
    # replayed request can never undo a newer update.
    claim = db.session.execute(sa.update(PoetryPublisher).where(
        PoetryPublisher.id == 1, PoetryPublisher.public_key == public_key,
        PoetryPublisher.last_stamp < stamp).values(last_stamp=stamp))
    if claim.rowcount != 1:
        db.session.rollback()
        abort(409)
    existing = {p.id: p for p in db.session.scalars(sa.select(Poem))}
    for position, fields in enumerate(rows):
        poem = existing.get(fields["id"])
        if poem is None:
            poem = Poem(**fields)
            db.session.add(poem)
        else:
            for key, value in fields.items():
                setattr(poem, key, value)
        poem.display_order = position
        poem.is_published = True
    # Only explicit withdrawals are hidden. No deletion on missing network data.
    for key in hidden:
        if key in existing:
            existing[key].is_published = False
    db.session.commit()
    return jsonify(stamp=stamp, received=len(rows))
