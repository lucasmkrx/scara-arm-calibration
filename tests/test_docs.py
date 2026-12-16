"""Exercise the published examples and the static pages, without network access."""

import json
import re
import subprocess
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from importlib.util import find_spec
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]


class ReadmeTests(unittest.TestCase):
    def test_python_example_and_cli_excerpt(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        code = readme.split("```python\n")[1].split("```")[0]
        example = subprocess.check_output([sys.executable, "-c", code], cwd=ROOT, text=True)
        self.assertIn("Held-out RMS error 0.0749 mm", example)
        report = subprocess.check_output(
            [sys.executable, "-m", "scara_arm_calibration", "--input", "examples/validation.json"],
            cwd=ROOT,
            text=True,
        )
        self.assertIn(readme.split("```text\n")[1].split("```")[0], report)


class Page(HTMLParser):
    def __init__(self, path):
        super().__init__()
        self.ids = set()
        self.links = []
        self.canonical = None
        self.description = None
        self.headings = 0
        self.html = path.read_text(encoding="utf-8")
        self.feed(self.html)
        self.close()

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if "id" in fields:
            self.ids.add(fields["id"])
        for key in ("href", "src"):
            if key in fields:
                self.links.append(fields[key])
        if tag == "link" and fields.get("rel") == "canonical":
            self.canonical = fields["href"]
        if tag == "meta" and fields.get("name") == "description":
            self.description = fields["content"]
        if tag == "h1":
            self.headings += 1


@unittest.skipUnless(find_spec("markdown"), "Install Markdown for the static site checks")
class SiteTests(unittest.TestCase):
    def test_links_metadata_and_indexes_match_the_site(self):
        from scripts.build_docs import PAGES, REPO, build

        base = "https://example.org/robot/project/"
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            build(out, base.rstrip("/"))
            pages = {path.name: Page(path) for path in out.glob("*.html")}
            self.assertEqual(set(pages), {page[0] for page in PAGES.values()})
            sitemap = ET.parse(out / "sitemap.xml")
            urls = {node.text for node in sitemap.findall(".//{*}loc")}
            self.assertEqual(urls, {page.canonical for page in pages.values()})
            self.assertEqual(len({p.description for p in pages.values()}), len(pages))
            index = (out / "llms.txt").read_text(encoding="utf-8")
            portfolio = "https://lucasgmarques.com/"
            case_study = portfolio + "projects/scara"
            self.assertIn(f"[Lucas Marques]({portfolio})", index)
            self.assertIn(f"({case_study})", index)
            for name, page in pages.items():
                with self.subTest(name=name):
                    self.assertEqual(page.headings, 1)
                    self.assertEqual(page.canonical, base if name == "index.html" else base + name)
                    self.assertIn(f"({page.canonical})", index)
                    data = json.loads(
                        re.search(r'<script type="application/ld\+json">(.*?)</script>', page.html)[1]
                    )
                    self.assertEqual(data["url"], page.canonical)
                    self.assertEqual(data["description"], page.description)
                    self.assertEqual(data["about"]["codeRepository"], REPO)
                    self.assertEqual(data["author"], data["about"]["author"])
                    self.assertEqual(data["author"]["name"], "Lucas Marques")
                    self.assertEqual(data["author"]["url"], portfolio)
                    self.assertEqual(data["about"]["subjectOf"]["url"], case_study)
                    self.assertIn(f'<a rel="author" href="{portfolio}">Lucas Marques</a>', page.html)
                    self.assertIn(case_study, page.links)
                    self.assertIn(f"<h1>{data['name']}</h1>", page.html)
                    for link in page.links:
                        url = urlsplit(link)
                        if url.scheme:
                            continue
                        target = url.path or name
                        self.assertTrue((out / target).is_file(), link)
                        if url.fragment:
                            self.assertIn(url.fragment, pages[target].ids)
