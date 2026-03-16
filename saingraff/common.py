from __future__ import annotations

from pathlib import Path

from rdflib import Namespace


ROOT = Path(__file__).resolve().parent.parent
ONTOLOGY_PATH = ROOT / "saingraff.ttl"
PROCESS_ONTOLOGY_PATH = ROOT / "saingraff-process.ttl"
SEED_PATH = ROOT / "data" / "seed" / "seed.ttl"
RAW_DIR = ROOT / "data" / "raw"
CURATION_DIR = ROOT / "data" / "curation"
PROMOTIONS_PATH = CURATION_DIR / "promotions.ttl"

SG = Namespace("https://saingraff.org/ontology#")
SGP = Namespace("https://saingraff.org/process#")
