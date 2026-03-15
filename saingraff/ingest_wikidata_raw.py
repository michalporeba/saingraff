from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import json
from pathlib import Path
import random
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from rdflib import Graph, Literal, RDF, RDFS, URIRef

from saingraff.common import RAW_DIR, SEED_PATH, SG


RAW_WIKIDATA_DIR = RAW_DIR / "wikidata"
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


@dataclass(frozen=True)
class IngestOptions:
    max_runtime_seconds: float | None
    max_seeds: int | None
    sleep_min_seconds: float
    sleep_max_seconds: float
    request_timeout_seconds: float
    reprocess: bool
    only_seed: str | None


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


def build_run_id() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def matches_seed_filter(seed: SeedEntity, only_seed: str | None) -> bool:
    if not only_seed:
        return True
    return only_seed == str(seed.uri) or only_seed == seed.slug


def load_processed_seed_statuses() -> dict[str, str]:
    statuses: dict[str, str] = {}
    if not RAW_WIKIDATA_DIR.exists():
        return statuses
    for manifest_path in sorted(RAW_WIKIDATA_DIR.glob("*/manifest.json")):
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for entry in manifest.get("entries", []):
            seed_uri = entry.get("seed_uri")
            status = entry.get("status")
            if isinstance(seed_uri, str) and isinstance(status, str):
                statuses[seed_uri] = status
    return statuses


def build_request(url: str, params: dict[str, str]) -> Request:
    full_url = f"{url}?{urlencode(params)}"
    return Request(full_url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})


def sleep_between_requests(options: IngestOptions) -> None:
    low = max(0.0, min(options.sleep_min_seconds, options.sleep_max_seconds))
    high = max(options.sleep_min_seconds, options.sleep_max_seconds)
    if high <= 0:
        return
    time.sleep(random.uniform(low, high))


def extract_retry_after(exc: HTTPError) -> float | None:
    value = exc.headers.get("Retry-After")
    if value is None:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        return None


def request_json(url: str, params: dict[str, str], options: IngestOptions) -> tuple[dict[str, Any], float | None]:
    request = build_request(url, params)
    try:
        with urlopen(request, timeout=options.request_timeout_seconds) as response:
            payload = response.read().decode("utf-8")
        return json.loads(payload), None
    except HTTPError as exc:
        retry_after = extract_retry_after(exc) if exc.code in {425, 429} else None
        raise RequestFailure(exc, retry_after) from exc
    except (URLError, TimeoutError) as exc:
        raise RequestFailure(exc, None) from exc


def search_by_label(label: str, language: str, options: IngestOptions) -> tuple[dict[str, Any], float | None]:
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
        options,
    )


def lookup_by_id(wikidata_id: str, options: IngestOptions) -> tuple[dict[str, Any], float | None]:
    return request_json(
        WIKIDATA_API,
        {
            "action": "wbgetentities",
            "format": "json",
            "ids": wikidata_id,
            "props": "labels|descriptions|aliases|sitelinks|claims",
        },
        options,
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


class RequestFailure(Exception):
    def __init__(self, cause: Exception, retry_after_seconds: float | None) -> None:
        super().__init__(str(cause))
        self.cause = cause
        self.retry_after_seconds = retry_after_seconds


def execute_lookup(
    seed: SeedEntity,
    payload_func,
    request_meta: dict[str, Any],
    options: IngestOptions,
    responses_dir: Path,
    manifest: dict[str, Any],
    errors: list[str],
    filename: str,
) -> None:
    request_started = time.monotonic()
    try:
        payload, _ = payload_func()
        elapsed = round(time.monotonic() - request_started, 3)
        write_json(responses_dir / filename, payload)
        manifest["entries"].append(
            {
                "seed_uri": str(seed.uri),
                "status": "processed",
                "filename": f"responses/{filename}",
                "outcome": outcome_type(payload),
                "request_elapsed_seconds": elapsed,
                **request_meta,
            }
        )
    except RequestFailure as exc:
        elapsed = round(time.monotonic() - request_started, 3)
        entry = {
            "seed_uri": str(seed.uri),
            "status": "error",
            "request_elapsed_seconds": elapsed,
            "error": str(exc.cause),
            **request_meta,
        }
        if exc.retry_after_seconds is not None:
            entry["retry_after_seconds"] = exc.retry_after_seconds
            time.sleep(exc.retry_after_seconds)
        manifest["entries"].append(entry)
        errors.append(f"{seed.uri}: {exc.cause}")


def run_ingestion(options: IngestOptions) -> int:
    seeds = [seed for seed in load_seed_entities(SEED_PATH) if matches_seed_filter(seed, options.only_seed)]
    processed_statuses = load_processed_seed_statuses()
    current_run_id = build_run_id()
    run_dir = RAW_WIKIDATA_DIR / current_run_id
    responses_dir = run_dir / "responses"
    started_at = datetime.now(UTC)
    started_monotonic = time.monotonic()
    processed_seed_count = 0

    manifest: dict[str, Any] = {
        "run_id": current_run_id,
        "source": "wikidata",
        "created_at": started_at.isoformat(),
        "seed_path": str(SEED_PATH.relative_to(SEED_PATH.parent.parent.parent)),
        "mode": "raw-only",
        "controls": {
            "max_runtime_seconds": options.max_runtime_seconds,
            "max_seeds": options.max_seeds,
            "sleep_min_seconds": options.sleep_min_seconds,
            "sleep_max_seconds": options.sleep_max_seconds,
            "request_timeout_seconds": options.request_timeout_seconds,
            "reprocess": options.reprocess,
            "only_seed": options.only_seed,
        },
        "entries": [],
    }

    errors: list[str] = []
    for seed in seeds:
        if options.max_runtime_seconds is not None and (time.monotonic() - started_monotonic) >= options.max_runtime_seconds:
            manifest["entries"].append(
                {
                    "seed_uri": str(seed.uri),
                    "status": "skipped",
                    "reason": "max-runtime-reached",
                }
            )
            continue

        if options.max_seeds is not None and processed_seed_count >= options.max_seeds:
            manifest["entries"].append(
                {
                    "seed_uri": str(seed.uri),
                    "status": "skipped",
                    "reason": "max-seeds-reached",
                }
            )
            continue

        prior_status = processed_statuses.get(str(seed.uri))
        if not options.reprocess and prior_status == "processed":
            manifest["entries"].append(
                {
                    "seed_uri": str(seed.uri),
                    "status": "skipped",
                    "reason": "already-processed",
                }
            )
            continue

        processed_seed_count += 1
        if seed.wikidata_id:
            execute_lookup(
                seed,
                lambda: lookup_by_id(seed.wikidata_id or "", options),
                {
                    "search_type": "wikidata-id",
                    "search_value": seed.wikidata_id,
                },
                options,
                responses_dir,
                manifest,
                errors,
                f"{seed.slug}__id.json",
            )
            sleep_between_requests(options)
            continue

        if not seed.labels:
            manifest["entries"].append(
                {
                    "seed_uri": str(seed.uri),
                    "status": "error",
                    "reason": "no-labels-for-lookup",
                }
            )
            errors.append(f"{seed.uri}: no labels available for lookup")
            continue

        seen_pairs: set[tuple[str, str]] = set()
        label_counter = 0
        for label in seed.labels:
            if options.max_runtime_seconds is not None and (time.monotonic() - started_monotonic) >= options.max_runtime_seconds:
                manifest["entries"].append(
                    {
                        "seed_uri": str(seed.uri),
                        "status": "skipped",
                        "reason": "max-runtime-reached-during-seed",
                    }
                )
                break

            label_value = str(label["value"]).strip()
            language = label["lang"] or "en"
            key = (label_value, language)
            if not label_value or key in seen_pairs:
                continue
            seen_pairs.add(key)
            label_counter += 1
            suffix = "" if label_counter == 1 else f"_{label_counter}"
            execute_lookup(
                seed,
                lambda lv=label_value, lang=language: search_by_label(lv, lang, options),
                {
                    "search_type": "label",
                    "search_value": label_value,
                    "search_language": language,
                },
                options,
                responses_dir,
                manifest,
                errors,
                f"{seed.slug}__label_{language.replace('/', '-')}{suffix}.json",
            )
            sleep_between_requests(options)

    manifest["completed_at"] = datetime.now(UTC).isoformat()
    manifest["summary"] = {
        "seed_entities_seen": len(seeds),
        "seed_entities_attempted": processed_seed_count,
        "entries_written": len(manifest["entries"]),
        "errors": len(errors),
    }
    write_json(run_dir / "manifest.json", manifest)

    print(f"Wrote raw Wikidata run to {run_dir.relative_to(RAW_WIKIDATA_DIR.parent.parent)}")
    print(f"- Seed entities seen: {len(seeds)}")
    print(f"- Seed entities attempted: {processed_seed_count}")
    print(f"- Manifest entries: {len(manifest['entries'])}")
    if errors:
        print(f"- Errors: {len(errors)}")
        return 1
    return 0
