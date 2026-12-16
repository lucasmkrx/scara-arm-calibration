# Contributing to SCARA Arm Calibration

Keep the solver and CLI usable with the Python standard library. Run commands from the repository root with Python 3.10 or newer. The development tools and documentation renderer are optional for library users.

## Development checks

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e . -r requirements-dev.txt
python -m unittest discover -s tests -v
ruff check .
mypy scara_arm_calibration
python scripts/generate_figures.py
python scripts/benchmark.py
python scripts/build_docs.py
```

On Windows, activate the virtual environment with `.venv\Scripts\Activate.ps1` in PowerShell. Without the development packages, the standard-library tests still run. The tests that need the JSON Schema validator or Markdown renderer are skipped.

- For solver changes, test both successful fits and failure modes. Generate synthetic targets independently of the inverse kinematics under test. Check convergence, constraints and error on separate positions.
- When changing input fields, update the [schema](examples/input.schema.json), [reference](docs/reference.md), examples and CLI tests together. Preserve the default JSON output for existing callers.
- If results change, explain why. Recompute the tables in the [README](README.md) and [validation guide](docs/validation.md). Commit regenerated figures with their source.
- To report a bug, include the smallest reproducible input you can share, Python version, command, exit status and expected outcome. Remove private machine identifiers and sensitive measurements.

## Documentation preview

The site is generated from the README and the guides in `docs/`. The page list and descriptions are in [build_docs.py](scripts/build_docs.py). Templates and local assets live in `docs/site/`. Keep headings descriptive and put the direct answer in the first paragraph.

```bash
python scripts/build_docs.py
python -m http.server 8000 --bind 127.0.0.1 --directory build/site
```

Open [the local preview](http://127.0.0.1:8000/). Check links, code examples and mobile layout. The build also emits a sitemap, a Markdown resource index at `llms.txt`, structured data and copies of the example files. Generated HTML is ignored by Git.

## Optional publication

CI builds a downloadable preview without publishing it. If the maintainer chooses to publish after merging, set the [GitHub Pages source to GitHub Actions](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages) and run **Publish documentation** from `main`. Run it again for subsequent updates. The workflow uses the configured site URL. For a different host, pass the final absolute site URL, including its project path, to `scripts/build_docs.py --base-url` and serve `build/site/`.

Verify the published pages before linking the site from the GitHub About section. Check the canonical links, submit `sitemap.xml` in the relevant search consoles and review queries and indexing over time. A project subdirectory does not control the host’s [root robots.txt](https://developers.google.com/search/docs/crawling-indexing/robots/create-robots-txt). Check that host rules permit the intended [search crawlers](https://developers.openai.com/api/docs/bots). Search visibility and citations are not guaranteed.
