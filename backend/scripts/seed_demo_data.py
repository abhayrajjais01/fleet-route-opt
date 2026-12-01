"""
Demo data seeder for the AI Fleet Route Optimizer.

Seeds the Mumbai - Navi Mumbai - Pune network and plays out one believable working day through the app's own
services (see app/services/demo_data.py for the story). Idempotent: running it twice changes nothing.

    python -m scripts.seed_demo_data            # add anything missing
    python -m scripts.seed_demo_data --reset    # DEMO DATABASES ONLY: drop every table, then seed from scratch

Deployed servers seed themselves at start-up when SEED_DEMO_DATA=true (or =reset, for one deploy).
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.services.demo_data import DEMO_PASSWORD, seed  # noqa: E402,F401  (DEMO_PASSWORD re-exported for older callers)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reset", action="store_true", help="drop every table first (demo databases only)")
    played = seed(reset=parser.parse_args().reset)
    print("[SUCCESS] Demo data ready" + (": working day played." if played else ": already present, nothing changed."))
