"""Immutable draft revisions using the parent write's transaction."""

from uuid import uuid4


def capture_revision(cursor, user_id: str, draft_id: str, *, missing_only: bool = False) -> None:
    params = {"revision_id": uuid4().hex, "user_id": user_id, "draft_id": draft_id}
    guard = " AND revision_id IS NULL" if missing_only else ""
    cursor.execute(
        "UPDATE vidhoor_user_drafts SET revision_id = :revision_id "
        "WHERE draft_id = :draft_id AND user_id = :user_id" + guard,
        params,
    )
    if cursor.rowcount == 1:
        cursor.execute(
            """INSERT INTO vidhoor_draft_revisions (revision_id, draft_id, user_id, title, draft_content)
               SELECT revision_id, draft_id, user_id, title, draft_content FROM vidhoor_user_drafts
               WHERE revision_id = :revision_id AND draft_id = :draft_id AND user_id = :user_id""",
            params,
        )


def read_revision(cursor, user_id: str, draft_id: str, revision_id: str) -> dict | None:
    cursor.execute(
        """SELECT title, draft_content FROM vidhoor_draft_revisions
           WHERE revision_id = :revision_id AND draft_id = :draft_id AND user_id = :user_id""",
        {"revision_id": revision_id, "draft_id": draft_id, "user_id": user_id},
    )
    row = cursor.fetchone()
    if row is None:
        return None
    content = row[1].read() if hasattr(row[1], "read") else row[1]
    return {"title": str(row[0] or ""), "draft_content": str(content)}
