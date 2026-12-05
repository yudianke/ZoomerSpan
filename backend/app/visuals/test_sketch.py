import asyncio
import json
import os
import re
import tempfile
import unittest
import xml.dom.minidom as minidom
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from .cast import default_characters
from .generator import render_panels
from .sketch import BEATS, look_for, render_chapter_svgs, render_character_svg, render_panel_svg

CAST = {'style': 'manhwa', 'characters': default_characters('adventure')}
PANEL = {'id': 'p1', 'scene': 'Rin and Kai kneel beside a sunlit pond near a tree; a frog sits on a lily.',
         'alt_text': 'Two friends watch a frog at a pond.', 'emphasis': ['consumers'],
         'dialogue': [{'speaker': 'Rin', 'text': 'Look, a frog! It eats insects.'},
                      {'speaker': 'Kai', 'text': 'Actually, frogs are consumers.'}]}
EVIL = {'id': 'evil', 'scene': 'Rin reads <script>alert(1)</script> & "quotes" \'here\'',
        'dialogue': [{'speaker': 'Rin', 'text': '<script>alert(document.cookie)</script> Tom & Jerry </text><svg onload=alert(1)>'},
                     {'speaker': '<b>Kai</b>', 'text': 'x\x00y\x1fz &amp; &lt;'}],
        'emphasis': ['<img src=x onerror=alert(1)>'], 'alt_text': '"><script>1</script>'}


def parse(svg):
    return minidom.parseString(svg.encode('utf-8'))


class SketchTests(unittest.TestCase):
    def test_same_seed_same_output_and_other_ids_differ(self):
        a = render_panel_svg(PANEL, CAST, 'manhwa')
        self.assertEqual(a, render_panel_svg(dict(PANEL), CAST, 'manhwa'))
        self.assertEqual(a, render_panel_svg(PANEL, CAST, 'manhwa', seed=None))
        self.assertNotEqual(a, render_panel_svg({**PANEL, 'id': 'p2'}, CAST, 'manhwa'))
        self.assertNotEqual(a, render_panel_svg(PANEL, CAST, 'manhwa', seed=7))
        self.assertEqual(render_panel_svg(PANEL, CAST, 'manhwa', seed=7), render_panel_svg(PANEL, CAST, 'manhwa', seed=7))
        c = CAST['characters'][0]
        self.assertEqual(render_character_svg(c, 1), render_character_svg(c, 1))

    def test_valid_xml_for_every_style_and_beat(self):
        for style in ('manhwa', 'manga', 'comic'):
            for beat in BEATS:
                doc = parse(render_panel_svg({**PANEL, 'beat': beat}, CAST, style))
                self.assertEqual(doc.documentElement.getAttribute('viewBox'), '0 0 800 600')
        for c in CAST['characters']:
            parse(render_character_svg(c, style='manga'))

    def test_hostile_text_is_escaped_and_nothing_executable_is_emitted(self):
        for style in ('manhwa', 'manga', 'comic'):
            svg = render_panel_svg(EVIL, CAST, style)
            parse(svg)
            self.assertNotIn('\x00', svg)
            self.assertIn('&lt;script&gt;', svg)
            self.assertNotIn('<script', svg.lower())
            self.assertIn('&amp;', svg)
            self.assertEqual(re.findall(r'https?://[^"\s]+', svg), ['http://www.w3.org/2000/svg'])
            names = {n.tagName for n in parse(svg).getElementsByTagName('*')}
            self.assertFalse(names & {'script', 'foreignObject', 'image', 'iframe', 'use', 'a', 'style', 'animate', 'set'}, names)
            attrs = {a for n in parse(svg).getElementsByTagName('*') for a in n.attributes.keys()}
            self.assertFalse({a for a in attrs if a.lower().startswith('on') or 'href' in a.lower()})
        char = render_character_svg({'id': 'x', 'name': '<script>alert(1)</script>', 'appearance': '"><svg onload=1>'})
        parse(char)
        self.assertNotIn('<script', char)

    def test_missing_and_malformed_fields_never_raise(self):
        weird = [{}, None, {'id': None}, {'id': 'a'}, {'id': 'a', 'scene': None, 'dialogue': None},
                 {'id': 'a', 'dialogue': 'just a string'}, {'id': 'a', 'dialogue': ['plain', 5, None, {'speaker': None}, {'text': 'only text'}]},
                 {'id': 'a', 'dialogue': {'speaker': 'Rin'}}, {'id': 'a', 'emphasis': 'text'}, {'id': 'a', 'emphasis': [None, 3, '']},
                 {'id': 'a', 'scene': 'x' * 5000, 'dialogue': [{'speaker': 'Rin', 'text': 'word ' * 800}] * 6},
                 {'id': 'a', 'dialogue': [{'speaker': 'Ghost', 'text': 'Boo!'}]}, {'id': 'a', 'dialogue': [{'speaker': 'Narrator', 'text': 'Meanwhile...'}]},
                 {'id': 'a', 'scene': '日本語のシーン', 'dialogue': [{'speaker': 'リン', 'text': 'これは日本語の長いセリフです。' * 8}]},
                 SimpleNamespace(id='o', scene='obj', dialogue=[], alt_text='x')]
        casts = [None, {}, [], CAST, CAST['characters'], {'characters': [{}]}, {'characters': [{'name': 'Z'}, 'bad', None]},
                 {'style': 'weird', 'characters': 'nope'}, 'text', 5]
        for panel in weird:
            for cast in casts:
                for style in (None, 'manga', 'unknown', 3):
                    parse(render_panel_svg(panel, cast, style, index=2))
        for ch in ({}, None, {'name': ''}, {'appearance': 5}, 'str', {'name': 'N', 'palette': None}):
            parse(render_character_svg(ch))

    def test_long_dialogue_stays_bounded(self):
        svg = render_panel_svg({'id': 'a', 'dialogue': [{'speaker': 'Rin', 'text': 'word ' * 2000}] * 5}, CAST)
        self.assertLess(len(svg), 400_000)
        self.assertLessEqual(len(parse(svg).getElementsByTagName('title')), 1)

    def test_accessibility_text_and_dialogue_in_svg(self):
        svg = render_panel_svg(PANEL, CAST)
        root = parse(svg).documentElement
        self.assertEqual(root.getAttribute('role'), 'img')
        ids = root.getAttribute('aria-labelledby').split()
        self.assertEqual(len(ids), 2)
        title, desc = root.getElementsByTagName('title')[0], root.getElementsByTagName('desc')[0]
        self.assertEqual({title.getAttribute('id'), desc.getAttribute('id')}, set(ids))
        self.assertEqual(title.firstChild.data, PANEL['alt_text'])
        self.assertIn('Look, a frog! It eats insects.', desc.firstChild.data)
        self.assertIn('Rin: Look', desc.firstChild.data)
        visible = ' '.join(''.join(c.data for c in t.childNodes if c.nodeType == 3) + ''.join(s.firstChild.data for s in t.getElementsByTagName('tspan'))
                           for t in root.getElementsByTagName('text'))
        self.assertIn('Look,', visible)
        self.assertIn('Actually,', visible)

    def test_style_manga_is_black_and_white_tone_manhwa_comic_are_flat_colour(self):
        manga = render_panel_svg(PANEL, CAST, 'manga')
        self.assertIn('<pattern', manga)
        self.assertIn('url(#tm', manga)
        self.assertNotIn('#d9453d', manga)  # no colour fills for characters or props
        self.assertNotIn('#4caf6a', manga)
        for style in ('manhwa', 'comic'):
            svg = render_panel_svg(PANEL, CAST, style)
            self.assertIn('#4caf6a', svg)
            self.assertNotIn('url(#tm', svg)
            self.assertIn('fill="url(#ht', svg)
        self.assertNotEqual(render_panel_svg(PANEL, CAST, 'manhwa'), render_panel_svg(PANEL, CAST, 'comic'))
        self.assertEqual(render_panel_svg(PANEL, {**CAST, 'style': 'manga'}), render_panel_svg(PANEL, CAST, 'manga'))

    def test_character_look_is_stable_across_panels_and_follows_the_description(self):
        rin = CAST['characters'][0]
        self.assertEqual(look_for(rin), look_for(dict(rin)))
        look = look_for(rin)
        self.assertEqual(look['hair_style'], 'spiky')
        self.assertTrue(look['goggles'] and look['scarf'])
        self.assertTrue(look_for(CAST['characters'][1])['glasses'])
        self.assertTrue(look_for(CAST['characters'][1])['backpack'])
        self.assertEqual(look_for(CAST['characters'][2])['kind'], 'animal')
        self.assertNotEqual(look['outfit'], look_for(CAST['characters'][1])['outfit'])
        p2 = render_panel_svg({**PANEL, 'id': 'zzz'}, CAST)
        self.assertIn(look['outfit'], p2)
        self.assertIn(look['hair'], p2)
        # only the character's own fields matter: a description-only character (draft format) is stable too
        a = look_for({'id': 'nova', 'name': 'Nova', 'description': 'Short dark hair, green jacket, silver compass.'})
        self.assertEqual(a, look_for({'id': 'nova', 'name': 'Nova', 'description': 'Short dark hair, green jacket, silver compass.'}))
        self.assertEqual(a['outfit'], '#4caf6a')

    def test_props_follow_scene_keywords(self):
        def with_scene(scene):
            return render_panel_svg({'id': 'k', 'scene': scene, 'dialogue': []}, CAST)
        self.assertNotEqual(with_scene('A tall tree in a forest.'), with_scene('A bubbling flask in the lab.'))
        self.assertIn('#f5c542', with_scene('The sun rises.'))  # sun body
        self.assertEqual(with_scene('xyz qqq'), with_scene('xyz qqq'))

    def test_beats_change_the_picture(self):
        by = {b: render_panel_svg({**PANEL, 'beat': b}, CAST) for b in BEATS}
        self.assertEqual(len(set(by.values())), 4)
        self.assertIn('Strip beat: ketsu.', by['ketsu'])
        # without a beat, position decides (every four cells repeat) and a p<N> id works too
        self.assertEqual(render_panel_svg({**PANEL, 'id': 'p3'}, CAST), render_panel_svg({**PANEL, 'id': 'p3', 'beat': 'ten'}, CAST))
        self.assertIn('Strip beat: ten.', render_panel_svg({**PANEL, 'id': 'weird'}, CAST, index=6))
        self.assertNotIn('Strip beat', render_panel_svg({**PANEL, 'id': 'weird'}, CAST))

    def test_at_most_two_bubbles(self):
        panel = {'id': 'a', 'dialogue': [{'speaker': 'Rin', 'text': 'first line'}, {'speaker': 'Kai', 'text': 'second line'},
                                          {'speaker': 'Mochi', 'text': 'third line'}]}
        root = parse(render_panel_svg(panel, CAST)).documentElement
        text = ' '.join(t.toxml() for t in root.getElementsByTagName('text'))
        self.assertIn('first', text)
        self.assertIn('second', text)
        self.assertNotIn('third', text)
        self.assertIn('third line', root.getElementsByTagName('desc')[0].firstChild.data)  # nothing lost for assistive tech


class SketchFilesTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / 'media'
        self.draft = {'visual_style': 'manga', 'characters': [{'id': 'nova', 'name': 'Nova', 'description': 'Short dark hair, green jacket.'}],
                      'panels': [{**PANEL, 'id': f'p{i}', 'dialogue': [{'speaker': 'Nova', 'text': f'Line {i}'}]} for i in range(1, 5)]}

    def tearDown(self):
        self.tmp.cleanup()

    def test_chapter_files_urls_and_idempotence(self):
        out = render_chapter_svgs(self.draft, 'chap-1', self.root)
        self.assertEqual(out['visual_mode'], 'placeholder')
        self.assertEqual(out['images']['p3'], '/media/chap-1/p3.svg')
        file = self.root / 'chap-1' / 'p3.svg'
        parse(file.read_text())
        mtime = file.stat().st_mtime_ns
        (self.root / 'chap-1' / 'p1.webp').write_bytes(b'stale')
        render_chapter_svgs(self.draft, 'chap-1', self.root)
        self.assertEqual(file.stat().st_mtime_ns, mtime)
        self.assertFalse((self.root / 'chap-1' / 'p1.webp').exists())
        self.assertEqual(set(render_chapter_svgs(self.draft, 'chap-1', self.root, only={'p2'})['images']), {'p2'})
        with self.assertRaises(ValueError):
            render_chapter_svgs(self.draft, '../escape', self.root)

    async def test_render_panels_falls_back_to_svg_sketches(self):
        with patch.dict(os.environ, {'VISUAL_MODE': 'demo'}):
            result = await render_panels(self.draft, 'chap-2', media_root=self.root)
        self.assertEqual(result['visual_mode'], 'placeholder')
        self.assertTrue(all(u.endswith('.svg') for u in result['images'].values()))
        svg = (self.root / 'chap-2' / 'p2.svg').read_text()
        self.assertIn('Line 2', svg)
        self.assertIn('url(#tm', svg)  # manga tone

    async def test_failed_provider_call_gets_a_sketch(self):
        class Boom:
            class images:
                @staticmethod
                async def generate(**kw):
                    raise RuntimeError('provider down')
        with patch.dict(os.environ, {'VISUAL_MODE': 'live'}):
            result = await render_panels(self.draft, 'chap-3', media_root=self.root, client=Boom())
        self.assertEqual(result['errors'], {f'p{i}': 'RuntimeError' for i in range(1, 5)})
        self.assertTrue((self.root / 'chap-3' / 'p1.svg').exists())

    async def test_sixteen_panel_chapter_with_strip_fields(self):
        beats = BEATS * 4
        draft = {**self.draft, 'panels': [{**PANEL, 'id': f'p{i + 1}', 'strip_id': f's{i // 4 + 1}', 'beat': beats[i], 'role': 'teach'} for i in range(16)]}
        with patch.dict(os.environ, {'VISUAL_MODE': 'demo'}):
            result = await render_panels(draft, 'chap-4', media_root=self.root)
        self.assertEqual(len(result['images']), 16)
        self.assertIn('Strip beat: ten.', (self.root / 'chap-4' / 'p7.svg').read_text())

    def test_cast_portrait_placeholder_is_svg(self):
        from .cast_refs import placeholder_portrait
        data = placeholder_portrait(CAST['characters'][0], 'comic')
        self.assertTrue(data.startswith(b'<svg'))
        parse(data.decode())


if __name__ == '__main__':
    unittest.main()
