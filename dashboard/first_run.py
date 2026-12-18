"""Build the loan book on first run, so the dashboard works from a clean clone.

Generated data is not in git (docs/technical-notes.md, "Why generated data is not in git"). Locally you
build it with Quick start steps 1-2; a host such as Streamlit Community Cloud only runs
`streamlit run dashboard/app.py`. So when the database is missing, the app runs the same
two commands itself, with the same fixed seeds, and gets the same book:

    python data_generation/build_sa2_areas.py --out output/sa2_areas.csv
    python data_generation/generate_sa_mortgages.py --n 50000 --seed 20261210 \
        --sa2-areas output/sa2_areas.csv --out output

Step 1 needs South Australia's SA2 boundaries. The SA-only cut (about 3 MB) is committed
at data/abs/sa2_2021_sa.gpkg, so no ABS download is needed on the host. Both steps take
under 10 seconds together.

The build goes to a temporary folder first and is moved into place at the end, so an
interrupted build never leaves a half-written database for the next visitor.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
N_LOANS = 50_000
SEED = 20261210  # the book's seed, as in README Quick start step 2


def _run(args: list[str]) -> None:
    r = subprocess.run([sys.executable, *args], cwd=ROOT, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"{' '.join(args[:1])} failed:\n{r.stdout}\n{r.stderr}")


def build_database(out_dir: str) -> str:
    """Run Quick start steps 1-2 into out_dir; return the SQLite path."""
    os.makedirs(out_dir, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix=".build-", dir=out_dir)
    try:
        areas = os.path.join(tmp, "sa2_areas.csv")
        _run([os.path.join("data_generation", "build_sa2_areas.py"), "--out", areas])
        _run([os.path.join("data_generation", "generate_sa_mortgages.py"), "--n", str(N_LOANS),
              "--seed", str(SEED), "--sa2-areas", areas, "--out", tmp])
        # Move into place: sa2_areas.csv and csv/ first, the database last (its presence means "built").
        for name in ("sa2_areas.csv", "csv"):
            dest = os.path.join(out_dir, name)
            if not os.path.exists(dest):
                shutil.move(os.path.join(tmp, name), dest)
        db = os.path.join(out_dir, "sa_mortgages.sqlite")
        os.replace(os.path.join(tmp, "sa_mortgages.sqlite"), db)
        return db
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    print("wrote", build_database(os.path.join(ROOT, "output")))
