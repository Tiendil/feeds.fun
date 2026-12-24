from typing import Any

from psycopg import Connection
from yoyo import step

__depends__ = {"20260529_01_c0DeX-feed-site-url"}


def apply_step(conn: Connection[dict[str, Any]]) -> None:
    cursor = conn.cursor()
    cursor.execute("ALTER TABLE f_feeds ADD COLUMN similarity_uid TEXT")
    cursor.execute("UPDATE f_feeds SET similarity_uid = '', updated_at = CURRENT_TIMESTAMP")
    cursor.execute("ALTER TABLE f_feeds ALTER COLUMN similarity_uid SET NOT NULL")


def rollback_step(conn: Connection[dict[str, Any]]) -> None:
    cursor = conn.cursor()
    cursor.execute("ALTER TABLE f_feeds DROP COLUMN similarity_uid")


steps = [step(apply_step, rollback_step)]
