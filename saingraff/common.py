from __future__ import annotations

from pathlib import Path

from rdflib import Namespace


ROOT = Path(__file__).resolve().parent.parent
ONTOLOGY_PATH = ROOT / "saingraff.ttl"
SEED_PATH = ROOT / "data" / "seed" / "seed.ttl"
RAW_DIR = ROOT / "data" / "raw"

SG = Namespace("https://saingraff.org/ontology#")
