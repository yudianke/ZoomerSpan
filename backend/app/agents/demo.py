"""Run from the repo root. Offline: python -m backend.app.agents.demo   Paid: add --live."""
import argparse
import asyncio
import json
import logging
from pathlib import Path
from . import extract_knowledge, generate_chapter, personalize, validate_chapter

SAMPLES = Path(__file__).resolve().parent / 'samples'


async def live(pages):
    knowledge = await extract_knowledge(pages)
    chapter = await generate_chapter(knowledge, 'adventure', 'beginner')
    report = await validate_chapter(pages, knowledge, chapter)
    if not report['passed']:
        chapter = await generate_chapter(knowledge, 'adventure', 'beginner',
                                         feedback=report['correction_instructions'])
        report = await validate_chapter(pages, knowledge, chapter)
    wrong = (chapter['quiz']['correct_index'] + 1) % len(chapter['quiz']['options'])
    return {'knowledge': knowledge, 'chapter': chapter, 'validation': report,
            'personalization': await personalize(chapter, wrong)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true', help='call the paid API')
    parser.add_argument('--text', help='path to a UTF-8 source text file')
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    if not args.live:
        print((SAMPLES / 'pipeline.json').read_text(encoding='utf-8'))
        return
    path = Path(args.text) if args.text else SAMPLES / 'source.txt'
    result = asyncio.run(live([path.read_text(encoding='utf-8')]))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
