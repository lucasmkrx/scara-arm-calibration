"""Build the static documentation from the same Markdown readers see on GitHub."""

from __future__ import annotations

import argparse
import json
from html import escape
from pathlib import Path
from shutil import copyfile
from string import Template
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

from markdown import Markdown

ROOT = Path(__file__).resolve().parents[1]
THEME = ROOT / "docs/site"
REPO = "https://github.com/lucasmkrx/scara-arm-calibration"
AUTHOR = "Lucas Marques"
PORTFOLIO = "https://lucasgmarques.com/"
CASE_STUDY = PORTFOLIO + "projects/scara"
DEFAULT_URL = "https://lucasmkrx.github.io/scara-arm-calibration/"
PAGES = {
    "README.md": (
        "index.html",
        "Overview",
        "Calibrate a two-link SCARA arm from XY pairs in Python. Fit link lengths, joint references "
        "and base position, then check held-out errors with the CLI or API.",
    ),
    "docs/guide.md": (
        "guide.html",
        "Guide",
        "Choose SCARA calibration points, check reachability and understand nominal inverse kinematics, "
        "parameter bounds and the two-link forward model.",
    ),
    "docs/reference.md": (
        "reference.html",
        "CLI & API",
        "Use scara-calibrate, solve_calibration, predict_position and evaluate_calibration. "
        "Find JSON input fields, units, output metrics and exit codes.",
    ),
    "docs/validation.md": (
        "validation.html",
        "Validation",
        "Compare a six-parameter SCARA fit with an XY offset on held-out synthetic poses. "
        "Reproduce the benchmark and validate your own measurements.",
    ),
}


def local_link(source: Path, link: str, out: Path) -> str:
    """Keep docs and data local, point source files back to the repository."""
    url = urlsplit(link)
    if url.scheme or not url.path:
        return link
    path = (source.parent / url.path).resolve()
    relative = path.relative_to(ROOT).as_posix()
    if not path.is_file():
        raise ValueError(f"Broken link in {source.name}: {link}")
    if relative in PAGES:
        dest = PAGES[relative][0]
    elif relative.startswith(("docs/figures/", "examples/")):
        dest = relative.removeprefix("docs/")
        (out / dest).parent.mkdir(parents=True, exist_ok=True)
        copyfile(path, out / dest)
    else:
        dest = f"{REPO}/blob/main/{relative}"
    return dest + ("#" + url.fragment if url.fragment else "")


def build(out: Path, base_url: str) -> None:
    """Render all pages, their metadata, a sitemap and a plain Markdown index."""
    base = base_url.rstrip("/") + "/"
    url = urlsplit(base)
    if url.scheme not in ("https", "http") or not url.netloc or url.query or url.fragment:
        raise ValueError("Expected an absolute site URL without a query or fragment")
    out.mkdir(parents=True, exist_ok=True)
    template = Template((THEME / "page.html").read_text(encoding="utf-8"))
    for asset in ("style.css", "arm.svg", "mark.svg"):
        copyfile(THEME / asset, out / asset)

    sitemap = ET.Element("urlset", xmlns="http://www.sitemaps.org/schemas/sitemap/0.9")
    index = [
        "# SCARA Arm Calibration",
        "",
        "> " + PAGES["README.md"][2],
        "",
        f"Created by [{AUTHOR}]({PORTFOLIO}). See the [SCARA case study]({CASE_STUDY}).",
        "",
        "## Documentation",
        "",
    ]
    author = {"@type": "Person", "@id": PORTFOLIO + "#person", "name": AUTHOR, "url": PORTFOLIO}
    software = {
        "@type": "SoftwareSourceCode",
        "@id": REPO + "#software",
        "name": "SCARA Arm Calibration",
        "codeRepository": REPO,
        "programmingLanguage": "Python",
        "runtimePlatform": "Python 3.10+",
        "license": REPO + "/blob/main/LICENSE",
        "author": author,
        "subjectOf": {"@type": "WebPage", "url": CASE_STUDY},
        "description": PAGES["README.md"][2],
    }
    for source, (filename, label, description) in PAGES.items():
        canonical = base if filename == "index.html" else base + filename
        ET.SubElement(ET.SubElement(sitemap, "url"), "loc").text = canonical
        path = ROOT / source
        md = Markdown(
            extensions=["fenced_code", "tables", "toc", "sane_lists"],
            extension_configs={"toc": {"toc_depth": "2-2"}},
        )
        body = ET.fromstring("<article>" + md.convert(path.read_text(encoding="utf-8")) + "</article>")
        for tag, attr in (("a", "href"), ("img", "src")):
            for element in body.iter(tag):
                element.set(attr, local_link(path, element.attrib[attr], out))
        heading, lead = body[0], body[1]
        title = heading.text
        if heading.tag != "h1" or not title or lead.tag != "p":
            raise ValueError(f"Start {source} with a title and summary paragraph")
        body.remove(heading)
        body.remove(lead)
        index.append(f"- [{title}]({canonical}): {description}")
        metadata = {
            "@context": "https://schema.org",
            "@type": "WebPage" if filename == "index.html" else "TechArticle",
            "name": title,
            "headline": title,
            "description": description,
            "url": canonical,
            "inLanguage": "en",
            "author": author,
            "about": software,
        }
        nav = []
        for target, name, _ in PAGES.values():
            active = ' aria-current="page"' if filename == target else ""
            nav.append(f'<a href="{target}"{active}>{escape(name)}</a>')

        page = template.substitute(
            title=escape(title),
            description=escape(description),
            canonical=escape(canonical),
            repo=REPO,
            author=escape(AUTHOR),
            portfolio=PORTFOLIO,
            case_study=CASE_STUDY,
            source=source,
            nav="\n".join(nav),
            section=escape(label),
            metadata=json.dumps(metadata, ensure_ascii=False).replace("<", r"\u003c"),
            lead=ET.tostring(lead, encoding="unicode", method="html"),
            content=ET.tostring(body, encoding="unicode", method="html"),
            toc=md.toc,
        )
        (out / filename).write_text(page, encoding="utf-8")
    ET.ElementTree(sitemap).write(out / "sitemap.xml", encoding="utf-8", xml_declaration=True)
    index.extend(["", "## Source and data", "", f"- [Source code and license]({REPO})"])
    for name in ("sample.json", "validation.json", "input.schema.json"):
        index.append(f"- [{name}]({base}examples/{name})")
    (out / "llms.txt").write_text("\n".join(index) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=DEFAULT_URL, help="Public URL including any project path")
    args = parser.parse_args()
    build(ROOT / "build/site", args.base_url)
