"""Module/Lesson structure from a document: level-1 sections are Modules, deeper ones Lessons."""
import logging

log = logging.getLogger(__name__)


def build_structure(document: dict) -> list[dict]:
    """[{id, title, sections:[{id, title}]}] in reading order.

    - `document["sections"]` (zs-pdf-extract): level 1 starts a Module; deeper levels are Lessons of the
      current Module. Sections that precede any level-1 heading fall into an implicit module.
    - No sections (legacy single-chapter demo): one Module with one Lesson, id "s1".
    """
    sections = [s for s in (document.get("sections") or []) if s.get("id")]
    title = document.get("title") or "Document"
    if not sections:
        log.info("structure document=%s source=legacy modules=1", document.get("id"))
        return [{"id": "m1", "title": title, "sections": [{"id": "s1", "title": title}]}]
    modules: list[dict] = []
    for section in sections:
        lesson = {"id": str(section["id"]), "title": section.get("title") or str(section["id"])}
        if int(section.get("level") or 1) <= 1 or not modules:
            if int(section.get("level") or 1) <= 1:
                modules.append({"id": lesson["id"], "title": lesson["title"], "sections": [lesson]})
            else:
                modules.append({"id": "m0", "title": title, "sections": [lesson]})
        else:
            modules[-1]["sections"].append(lesson)
    log.info("structure document=%s source=sections modules=%d lessons=%d", document.get("id"), len(modules), len(sections))
    return modules
