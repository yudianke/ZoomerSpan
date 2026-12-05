"""Run from repository root: python -m backend.app.visuals.demo [--live]."""
import argparse
import asyncio
import json
import logging
import os
from .generator import render_panels
from .storage import DEMO_ROOT

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true', help='Call the paid Image API using OPENAI_API_KEY')
    args = parser.parse_args()
    if args.live and not os.getenv('OPENAI_API_KEY'):
        parser.error('Set OPENAI_API_KEY locally before using --live')
    os.environ['VISUAL_MODE'] = 'live' if args.live else 'demo'
    logging.basicConfig(level=logging.INFO)
    draft = json.loads((DEMO_ROOT / 'chapter.json').read_text())
    print(json.dumps(asyncio.run(render_panels(draft, 'demo_food_chain')), indent=2))

if __name__ == '__main__':
    main()
