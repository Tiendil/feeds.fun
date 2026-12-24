from typing import Any

from psycopg import Connection, Cursor
from psycopg.rows import tuple_row
from yoyo import step

from ffun.core.errors import Error
from ffun.domain.entities import AbsoluteUrl, FeedId, UrlUid
from ffun.domain.urls import url_to_similarity_uid, url_to_uid

__depends__ = {"20261224_01_c0DeX-feed-similarity-uid"}


def _stage_feed_uids(cursor: Cursor[tuple[Any, ...]], feeds: list[tuple[FeedId, str]]) -> tuple[FeedId, FeedId] | None:
    """Stage both UIDs and return the first pair of feeds with the same strict UID, if any."""
    cursor.execute("CREATE TEMP TABLE feed_uids (id UUID, uid TEXT, similarity_uid TEXT) ON COMMIT DROP")
    owners: dict[UrlUid, FeedId] = {}
    with cursor.copy("COPY feed_uids (id, uid, similarity_uid) FROM STDIN") as copy:
        for feed_id, raw_url in feeds:
            url = AbsoluteUrl(raw_url)
            uid = url_to_uid(url)
            if uid in owners:
                return owners[uid], feed_id
            owners[uid] = feed_id
            copy.write_row((feed_id, uid, url_to_similarity_uid(url)))
    return None


def apply_step(conn: Connection[dict[str, Any]]) -> None:
    # Check even on an empty database so the backend tests catch a version change.
    # Yoyo skips applied migrations. Updating the expected versions here would leave
    # existing installations with stale UIDs. Keep this migration's ID and dependencies.
    # Replace the entire apply_step, including this check, with a no-op and add a new
    # migration that checks the new versions and recalculates both UIDs for every feed.
    for calculate, expected_version in ((url_to_uid, 1), (url_to_similarity_uid, 1)):
        version = getattr(calculate, "_version", None)
        if version != expected_version:
            raise Error(
                message="Unexpected URL normalization version for feed UID migration",
                function=calculate.__name__,
                expected=expected_version,
                actual=version,
            )

    cursor = conn.cursor(row_factory=tuple_row)
    # Keep the set of feeds stable during calculation. Ordinary reads can continue
    # until ALTER TABLE takes an ACCESS EXCLUSIVE lock to rebuild the constraint.
    cursor.execute("LOCK TABLE f_feeds IN EXCLUSIVE MODE")
    cursor.execute("SELECT id, url FROM f_feeds")
    if cursor.rowcount == 0:
        return

    # The CLI shows local variables in tracebacks. Keep potentially private URLs and UIDs
    # inside the helper so a collision report contains only the two feed IDs.
    collision = _stage_feed_uids(cursor, cursor.fetchall())
    if collision is not None:
        raise Error(
            message="Two feeds would have the same UID",
            first_feed_id=str(collision[0]),
            second_feed_id=str(collision[1]),
        )

    # A new UID can still be held by a feed that is about to change its own UID.
    # Rebuild uniqueness on the final values in the same transaction.
    cursor.execute("ALTER TABLE f_feeds DROP CONSTRAINT idx_f_feeds_uid")
    cursor.execute(
        """
        UPDATE f_feeds AS f
        SET uid = u.uid, similarity_uid = u.similarity_uid, updated_at = CURRENT_TIMESTAMP
        FROM feed_uids AS u
        WHERE f.id = u.id
        """
    )
    cursor.execute("ALTER TABLE f_feeds ADD CONSTRAINT idx_f_feeds_uid UNIQUE (uid)")


def rollback_step(conn: Connection[dict[str, Any]]) -> None:
    # The original UID values cannot be recovered from the current normalization rules.
    pass


steps = [step(apply_step, rollback_step)]
