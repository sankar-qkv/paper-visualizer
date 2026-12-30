"""The delete list: files and vectors that nobody needs any more.

PostgreSQL cannot delete a file in the same step as a row. So the row is deleted and the file is written on this
list, both in one step. After that the list is worked off, now or later, until everything is really gone.
Only what is on the list gets deleted. We never guess which files are unused.
"""

import logging
import uuid
from collections.abc import Callable

from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy import select

from app import storage, vectors
from app.database import SessionLocal
from app.models import Leftover

logger = logging.getLogger(__name__)

DELETE: dict[str, Callable[[str], None]] = {
    "file": lambda key: storage.delete_file(key),
    "vectors": lambda document_id: vectors.delete_vectors(uuid.UUID(document_id)),
}


def clean_up() -> None:
    """Delete what is on the list. What does not work now stays on the list."""
    with SessionLocal() as db:
        todo = db.execute(select(Leftover.id, Leftover.kind).order_by(Leftover.created_at)).all()
        db.commit()
        off = set()
        for id_, kind in todo:
            if kind in off:
                continue  # its service did not answer a moment ago
            # skip_locked: somebody else is deleting this one right now.
            leftover = db.scalar(select(Leftover).where(Leftover.id == id_).with_for_update(skip_locked=True))
            if leftover:
                try:
                    DELETE[kind](leftover.target)
                    db.delete(leftover)
                except (BotoCoreError, ClientError, vectors.VectorsUnavailable) as error:
                    logger.warning("Could not delete %s yet: %s", kind, type(error).__name__)
                    off.add(kind)
            db.commit()
