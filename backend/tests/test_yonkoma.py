"""Demo and placeholder chapters are organised as yonkoma: strips of 4 panels, ki/sho/ten/ketsu."""
import pytest

from app.agents.story import structure_errors
from app.services import demo

BEATS = ["ki", "sho", "ten", "ketsu"]


def check_strips(draft, ids):
    panels, strips = draft["panels"], draft["strips"]
    assert 2 <= len(strips) <= 4 and len(panels) == 4 * len(strips)
    assert draft["segments"] == strips
    for strip in strips:
        members = [p for p in panels if p["strip_id"] == strip["id"]]
        assert [p["id"] for p in members] == strip["panel_ids"] and len(members) == 4
        assert [p["beat"] for p in members] == BEATS == [p["arc_beat"] for p in members]
    for panel in panels:
        assert len(panel["dialogue"]) <= 2 and all(len(d["text"].split()) <= 18 for d in panel["dialogue"])
        assert panel["source"]["quote"] and panel["sources"][0] == panel["source"]
        assert all(term.casefold() in " ".join(d["text"] for d in panel["dialogue"]).casefold() for term in panel["emphasis"])
    assert structure_errors({**draft, "arc": draft.get("arc")}, ids) == []


@pytest.mark.parametrize("kind", [None, "remediation", "advancement"])
def test_bundled_demo_chapter_is_two_strips(kind):
    check_strips(demo.chapter_draft(feedback={"kind": kind} if kind else None), {"concept_1"})


@pytest.mark.parametrize("count", [1, 2, 3, 5])
def test_generic_demo_chapter_scales_strips_with_concepts(count):
    excerpts = [f"Topic number {i} is explained by this sentence about topic {i} and nothing else at all." for i in range(count)]
    pages = [{"page": 1, "text": "\n\n".join(excerpts)}]
    concepts = [{"id": f"c{i}", "name": f"Topic {i}", "explanation": e, "source_page": 1, "source_excerpt": e}
                for i, e in enumerate(excerpts)]
    draft = demo.generic_draft(concepts, "Topics", pages)
    assert len(draft["strips"]) == max(2, min(4, count))
    check_strips(draft, {c["id"] for c in concepts})
