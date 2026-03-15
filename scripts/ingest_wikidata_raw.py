from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import json
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import RDF, RDFS


ROOT = Path(__file__).resolve().parent.parent
SEED_PATH = ROOT / "data" / "seed" / "seed.ttl"
RAW_WIKIDATA_DIR = ROOT / "data" / "raw" / "wikidata"

SG = Namespace("https://saingraff.org/ontology#")
WIKIDATA_API = "https://www.wikidata.org/w/api.php"
USER_AGENT = "SainGraff/0.1 (+https://saingraff.org; local ingestion tooling)"


@dataclass(frozen=True)
class SeedEntity:
    uri: URIRef
    labels: list[dict[str, str | None]]
    wikidata_id: str | None

    @property
    def slug(self) -> str:
        return str(self.uri).rstrip("/").rsplit("/", 1)[-1]


def load_seed_entities(seed_path: Path) -> list[SeedEntity]:
    graph = Graph()
    graph.parse(seed_path, format="turtle")
    entities: list[SeedEntity] = []
    for subject in sorted({s for s in graph.subjects(RDF.type, None) if isinstance(s, URIRef)}, key=str):
        labels: list[dict[str, str | None]] = []
        for value in graph.objects(subject, RDFS.label):
            if isinstance(value, Literal):
                labels.append({"value": str(value), "lang": value.language})
        wikidata_id = next((str(obj) for obj in graph.objects(subject, SG.wikidataId) if isinstance(obj, Literal)), None)
        entities.append(SeedEntity(uri=subject, labels=labels, wikidata_id=wikidata_id))
    return entities


def run_id() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def request_json(url: str, params: dict[str, str]) -> dict[str, Any]:
    full_url = f"{url}?{urlencode(params)}"
    request = Request(full_url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urlopen(request, timeout=30) as response:
        payload = response.read().decode("utf-8")
    return json.loads(payload)


def search_by_label(label: str, language: str) -> dict[str, Any]:
    return request_json(
        WIKIDATA_API,
        {
            "action": "wbsearchentities",
            "format": "json",
            "language": language,
            "uselang": language,
            "search": label,
            "limit": "10",
            "type": "item",
        },
    )


def lookup_by_id(wikidata_id: str) -> dict[str, Any]:
    return request_json(
        WIKIDATA_API,
        {
            "action": "wbgetentities",
            "format": "json",
            "ids": wikidata_id,
            "props": "labels|descriptions|aliases|sitelinks|claims",
        },
    )


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def outcome_type(payload: dict[str, Any]) -> str:
    if "search" in payload:
        results = payload.get("search", [])
        if len(results) == 0:
            return "no-match"
        if len(results) == 1:
            return "single-match"
        return "multi-match"
    if "entities" in payload:
        entities = payload.get("entities", {})
        if not entities:
            return "no-match"
        return "single-match"
    return "unknown"


def main() -> int:
    seeds = load_seed_entities(SEED_PATH)
    current_run_id = run_id()
    run_dir = RAW_WIKIDATA_DIR / current_run_id
    responses_dir = run_dir / "responses"

    manifest: dict[str, Any] = {
        "run_id": current_run_id,
        "source": "wikidata",
        "created_at": datetime.now(UTC).isoformat(),
        "seed_path": str(SEED_PATH.relative_to(ROOT)),
        "mode": "raw-only",
        "entries": [],
    }

    errors: list[str] = []
    for seed in seeds:
        if seed.wikidata_id:
            try:
                payload = lookup_by_id(seed.wikidata_id)
                filename = f"{seed.slug}__id.json"
                write_json(responses_dir / filename, payload)
                manifest["entries"].append(
                    {
                        "seed_uri": str(seed.uri),
                        "search_type": "wikidata-id",
                        "search_value": seed.wikidata_id,
                        "filename": f"responses/{filename}",
                        "outcome": outcome_type(payload),
                    }
                )
            except (HTTPError, URLError, TimeoutError) as exc:
                errors.append(f"{seed.uri} via id {seed.wikidata_id}: {exc}")
            continue

        if not seed.labels:
            errors.append(f"{seed.uri}: no labels available for lookup")
            continue

        seen_pairs: set[tuple[str, str]] = set()
        for label in seed.labels:
            label_value = str(label["value"]).strip()
            language = label["lang"] or "en"
            key = (label_value, language)
            if not label_value or key in seen_pairs:
                continue
            seen_pairs.add(key)
            try:
                payload = search_by_label(label_value, language)
                safe_lang = language.replace("/", "-")
                filename = f"{seed.slug}__label_{safe_lang}.json"
                if len(seen_pairs) > 1:
                    filename = f"{seed.slug}__label_{safe_lang}_{len(seen_pairs)}.json"
                write_json(responses_dir / filename, payload)
                manifest["entries"].append(
                    {
                        "seed_uri": str(seed.uri),
                        "search_type": "label",
                        "search_value": label_value,
                        "search_language": language,
                        "filename": f"responses/{filename}",
                        "outcome": outcome_type(payload),
                    }
                )
            except (HTTPError, URLError, TimeoutError) as exc:
                errors.append(f"{seed.uri} via label {label_value!r}@{language}: {exc}")

    write_json(run_dir / "manifest.json", manifest)

    if errors:
        print("Completed with errors:")
        for error in errors:
            print(f"- {error}")
        return 1

    print(f"Wrote raw Wikidata run to {run_dir.relative_to(ROOT)}")
    print(f"- Seed entities processed: {len(seeds)}")
    print(f"- Raw artifacts: {len(manifest['entries'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
