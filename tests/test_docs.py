"""Check GitHub documentation links and run the examples without network access."""

import re
import subprocess
import sys
import unittest
from pathlib import Path
from urllib.parse import urlsplit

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

    def test_repository_links_and_figures(self):
        for path in [ROOT / "README.md", ROOT / "CONTRIBUTING.md", *ROOT.glob("docs/*.md")]:
            text = path.read_text(encoding="utf-8")
            for link in re.findall(r"\]\(([^)]+)\)", text):
                url = urlsplit(link)
                if url.scheme:
                    continue
                with self.subTest(document=path.name, link=link):
                    target = path.parent / url.path if url.path else path
                    self.assertTrue(target.is_file(), f"Missing file: {target}")
                    if url.fragment:
                        headings = re.findall(r"^#+ (.+)$", target.read_text(encoding="utf-8"), re.MULTILINE)
                        anchors = {re.sub(r"[^\w -]", "", h.lower()).replace(" ", "-") for h in headings}
                        self.assertIn(url.fragment, anchors)
