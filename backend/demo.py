"""Load the checked-in, offline presentation episode as a normal reader record."""

import hashlib
import json

from .contracts import Audit, Knowledge, Preferences, Storyboard, World
from .db import ROOT, Document, Episode, Session
from .pipeline import integrity

DEMO_ID = "demo-food-chains"
DEMO_DIR = ROOT / "sample" / "food-chains"
SOURCE_NAME = "Siyavula · Grade 5 Natural Sciences and Technology"
SOURCE_PAGES = [91, 97, 100]


def load_demo():
    raw = (DEMO_DIR / "episode.json").read_bytes()
    payload = json.loads(raw)
    knowledge = Knowledge.model_validate(payload["knowledge"])
    storyboard = Storyboard.model_validate(payload["storyboard"])
    World.model_validate(payload["world"])
    audit = Audit.model_validate(payload["audit"])
    if not audit.passed or integrity(knowledge, storyboard, [{"page": page} for page in SOURCE_PAGES], 8):
        raise ValueError("The bundled demo storyboard did not pass validation.")
    if not all((DEMO_DIR / f"panel-{panel.number}.png").is_file() for panel in storyboard.panels):
        raise ValueError("The demo illustrations are missing.")

    with Session.begin() as db:
        document = db.get(Document, DEMO_ID)
        if document is None:
            document = Document(
                id=DEMO_ID, name=SOURCE_NAME, digest=hashlib.sha256(raw).hexdigest(),
                sample=True, pages=[], chapters=[{"title": "Food chains", "start": 89, "end": 108}],
            )
            db.add(document)
            db.flush()
        episode = db.get(Episode, DEMO_ID)
        if episode is None:
            episode = Episode(
                id=DEMO_ID, document_id=document.id, chapter=0, cache_key=DEMO_ID,
                stage="ready", progress=100, preferences=Preferences(genre="Adventure").model_dump(),
                payload=payload,
            )
            db.add(episode)
        elif episode.payload != payload:
            episode.payload = payload
    return episode
