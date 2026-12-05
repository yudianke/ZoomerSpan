"""One-off: generate the cover of every stored document that has none yet.  Run from `backend/`:

    python -m app.backfill_covers            # all documents
    python -m app.backfill_covers --force    # re-select every cover (deletes the cached cover first)

Idempotent: covers are cached per file hash, so a re-run only costs a file read per document."""
import argparse
import logging
import sys

from .config import Settings
from .db import Database
from .services import cover

log = logging.getLogger("app.backfill_covers")


def backfill(settings, database, force=False) -> dict:
    counts = {"documents": 0, "cover": 0, "none": 0, "missing_file": 0, "failed": 0}
    for document in database.documents():
        counts["documents"] += 1
        key = document.get("asset_key")
        if not key:
            counts["missing_file"] += 1
            continue
        try:
            if force:
                for path in cover._cover_paths(settings, key):
                    path.unlink(missing_ok=True)
            meta = cover.ensure_cover(settings, key)
        except Exception as error:  # noqa: BLE001 - keep going: one bad file must not stop the batch
            counts["failed"] += 1
            log.warning("backfill document=%s failed error=%s", document["id"], error)
            continue
        counts["cover" if meta else "none"] += 1
        log.info("backfill document=%s title=%r cover=%s", document["id"], document["title"], meta and (meta["method"], meta["page"]))
    return counts


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--force", action="store_true", help="discard cached covers and select them again")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = Settings.from_env()
    database = Database(settings.database_url)
    database.initialize()
    try:
        counts = backfill(settings, database, args.force)
    finally:
        database.close()
    print(counts)
    return 1 if counts["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
