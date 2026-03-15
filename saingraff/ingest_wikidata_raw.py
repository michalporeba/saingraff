from __future__ import annotations

from dataclasses import asdict, dataclass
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
RAW_WIKIDATA_CRAWLS_DIR = RAW_WIKIDATA_DIR / "crawls"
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


@dataclass(frozen=True)
class CrawlOptions:
    max_runtime_seconds: float | None
    max_seeds: int | None
    sleep_min_seconds: float
    sleep_max_seconds: float
    request_timeout_seconds: float
    reprocess: bool
    only_seed: str | None
    max_depth: int


@dataclass(frozen=True)
class CrawlNode:
    key: str
    wikidata_id: str | None
    seed_uri: str | None
    label: str | None
    language: str | None
    source: str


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
    for manifest_path in iter_manifest_paths(include_crawls=True):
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


def load_processed_frontier_statuses() -> dict[str, str]:
    statuses: dict[str, str] = {}
    for manifest_path in iter_manifest_paths(include_crawls=True):
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for entry in manifest.get("entries", []):
            frontier_key = entry.get("frontier_key")
            status = entry.get("status")
            if isinstance(frontier_key, str) and isinstance(status, str):
                statuses[frontier_key] = status
                continue
            seed_uri = entry.get("seed_uri")
            if isinstance(seed_uri, str) and isinstance(status, str):
                statuses[f"seed:{seed_uri}"] = status
    return statuses


def iter_manifest_paths(include_crawls: bool) -> list[Path]:
    manifest_paths = sorted(RAW_WIKIDATA_DIR.glob("*/manifest.json"))
    if include_crawls and RAW_WIKIDATA_CRAWLS_DIR.exists():
        manifest_paths.extend(sorted(RAW_WIKIDATA_CRAWLS_DIR.glob("*/pass-*/manifest.json")))
    return manifest_paths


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


def execute_frontier_lookup(
    node: CrawlNode,
    payload_func,
    request_meta: dict[str, Any],
    options: CrawlOptions,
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
                "frontier_key": node.key,
                "seed_uri": node.seed_uri,
                "wikidata_id": node.wikidata_id,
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
            "frontier_key": node.key,
            "seed_uri": node.seed_uri,
            "wikidata_id": node.wikidata_id,
            "status": "error",
            "request_elapsed_seconds": elapsed,
            "error": str(exc.cause),
            **request_meta,
        }
        if exc.retry_after_seconds is not None:
            entry["retry_after_seconds"] = exc.retry_after_seconds
            time.sleep(exc.retry_after_seconds)
        manifest["entries"].append(entry)
        errors.append(f"{node.key}: {exc.cause}")


def seed_frontier_key(seed: SeedEntity) -> str:
    if seed.wikidata_id:
        return f"wikidata:{seed.wikidata_id}"
    return f"seed:{seed.uri}"


def seed_to_frontier_node(seed: SeedEntity) -> CrawlNode:
    preferred_label = seed.labels[0] if seed.labels else {"value": None, "lang": None}
    key = seed_frontier_key(seed)
    return CrawlNode(
        key=key,
        wikidata_id=seed.wikidata_id,
        seed_uri=str(seed.uri),
        label=preferred_label["value"],
        language=preferred_label["lang"],
        source="seed",
    )


def serialize_crawl_node(node: CrawlNode) -> dict[str, Any]:
    return asdict(node)


def deserialize_crawl_node(payload: dict[str, Any]) -> CrawlNode | None:
    key = payload.get("key")
    source = payload.get("source")
    if not isinstance(key, str) or not isinstance(source, str):
        return None
    wikidata_id = payload.get("wikidata_id")
    seed_uri = payload.get("seed_uri")
    label = payload.get("label")
    language = payload.get("language")
    return CrawlNode(
        key=key,
        wikidata_id=wikidata_id if isinstance(wikidata_id, str) else None,
        seed_uri=seed_uri if isinstance(seed_uri, str) else None,
        label=label if isinstance(label, str) else None,
        language=language if isinstance(language, str) else None,
        source=source,
    )


def merge_frontier_nodes(nodes: list[CrawlNode]) -> list[CrawlNode]:
    merged: dict[str, CrawlNode] = {}
    for node in nodes:
        if node.key not in merged:
            merged[node.key] = node
            continue
        current = merged[node.key]
        merged[node.key] = CrawlNode(
            key=current.key,
            wikidata_id=current.wikidata_id or node.wikidata_id,
            seed_uri=current.seed_uri or node.seed_uri,
            label=current.label or node.label,
            language=current.language or node.language,
            source=current.source,
        )
    return [merged[key] for key in sorted(merged)]


def load_prior_discovered_frontier() -> list[CrawlNode]:
    if not RAW_WIKIDATA_CRAWLS_DIR.exists():
        return []
    nodes: list[CrawlNode] = []
    for crawl_path in sorted(RAW_WIKIDATA_CRAWLS_DIR.glob("*/crawl.json")):
        try:
            crawl_manifest = json.loads(crawl_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for crawl_pass in crawl_manifest.get("passes", []):
            discovered_frontier = crawl_pass.get("discovered_frontier", [])
            if not isinstance(discovered_frontier, list):
                continue
            for payload in discovered_frontier:
                if not isinstance(payload, dict):
                    continue
                node = deserialize_crawl_node(payload)
                if node is not None:
                    nodes.append(node)
    return merge_frontier_nodes(nodes)


def derive_frontier_from_payload(
    payload: dict[str, Any],
    *,
    source: str,
    exclude_keys: set[str] | None = None,
) -> list[CrawlNode]:
    exclude = exclude_keys or set()
    discovered: list[CrawlNode] = []
    seen: set[str] = set()
    if "search" in payload:
        for result in payload.get("search", []):
            if not isinstance(result, dict):
                continue
            wikidata_id = result.get("id")
            if not isinstance(wikidata_id, str) or not wikidata_id.startswith("Q"):
                continue
            key = f"wikidata:{wikidata_id}"
            if key in exclude or key in seen:
                continue
            seen.add(key)
            label = result.get("label")
            discovered.append(
                CrawlNode(
                    key=key,
                    wikidata_id=wikidata_id,
                    seed_uri=None,
                    label=label if isinstance(label, str) else None,
                    language=None,
                    source=source,
                )
            )
    if "entities" in payload:
        entities = payload.get("entities", {})
        if isinstance(entities, dict):
            for entity in entities.values():
                if not isinstance(entity, dict):
                    continue
                claims = entity.get("claims", {})
                if not isinstance(claims, dict):
                    continue
                for statements in claims.values():
                    if not isinstance(statements, list):
                        continue
                    for statement in statements:
                        if not isinstance(statement, dict):
                            continue
                        mainsnak = statement.get("mainsnak", {})
                        if not isinstance(mainsnak, dict) or mainsnak.get("datatype") != "wikibase-item":
                            continue
                        datavalue = mainsnak.get("datavalue", {})
                        if not isinstance(datavalue, dict):
                            continue
                        value = datavalue.get("value", {})
                        if not isinstance(value, dict):
                            continue
                        wikidata_id = value.get("id")
                        if not isinstance(wikidata_id, str) or not wikidata_id.startswith("Q"):
                            continue
                        key = f"wikidata:{wikidata_id}"
                        if key in exclude or key in seen:
                            continue
                        seen.add(key)
                        discovered.append(
                            CrawlNode(
                                key=key,
                                wikidata_id=wikidata_id,
                                seed_uri=None,
                                label=None,
                                language=None,
                                source=source,
                            )
                        )
    return discovered


def build_seed_pass_manifest(run_id: str, options: CrawlOptions, crawl_id: str, pass_index: int) -> dict[str, Any]:
    return {
        "run_id": run_id,
        "source": "wikidata",
        "mode": "raw-crawl",
        "crawl_id": crawl_id,
        "crawl_depth": pass_index,
        "created_at": datetime.now(UTC).isoformat(),
        "seed_path": str(SEED_PATH.relative_to(SEED_PATH.parent.parent.parent)),
        "controls": {
            "max_runtime_seconds": options.max_runtime_seconds,
            "max_seeds": options.max_seeds,
            "sleep_min_seconds": options.sleep_min_seconds,
            "sleep_max_seconds": options.sleep_max_seconds,
            "request_timeout_seconds": options.request_timeout_seconds,
            "reprocess": options.reprocess,
            "only_seed": options.only_seed,
            "max_depth": options.max_depth,
        },
        "entries": [],
    }


def build_frontier_pass_manifest(run_id: str, options: CrawlOptions, crawl_id: str, pass_index: int) -> dict[str, Any]:
    manifest = build_seed_pass_manifest(run_id, options, crawl_id, pass_index)
    manifest["frontier_mode"] = "wikidata-id"
    return manifest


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


def run_crawl(options: CrawlOptions) -> int:
    seeds = [seed for seed in load_seed_entities(SEED_PATH) if matches_seed_filter(seed, options.only_seed)]
    crawl_id = build_run_id()
    crawl_dir = RAW_WIKIDATA_CRAWLS_DIR / crawl_id
    crawl_dir.mkdir(parents=True, exist_ok=True)

    processed_statuses = load_processed_frontier_statuses()
    prior_frontier = [node for node in load_prior_discovered_frontier() if options.reprocess or processed_statuses.get(node.key) != "processed"]
    passes: list[dict[str, Any]] = []
    overall_errors: list[str] = []
    started_monotonic = time.monotonic()

    next_frontier = merge_frontier_nodes(prior_frontier)
    for pass_index in range(options.max_depth + 1):
        if pass_index == 0:
            run_id = f"{crawl_id}-pass-00"
            run_dir = crawl_dir / "pass-00"
            responses_dir = run_dir / "responses"
            manifest = build_seed_pass_manifest(run_id, options, crawl_id, pass_index)
            discovered_frontier: list[CrawlNode] = []
            processed_count = 0
            frontier_input = [seed_to_frontier_node(seed) for seed in seeds]
            errors: list[str] = []

            for seed in seeds:
                frontier_key = seed_frontier_key(seed)
                if options.max_runtime_seconds is not None and (time.monotonic() - started_monotonic) >= options.max_runtime_seconds:
                    manifest["entries"].append(
                        {
                            "frontier_key": frontier_key,
                            "seed_uri": str(seed.uri),
                            "status": "skipped",
                            "reason": "max-runtime-reached",
                        }
                    )
                    continue
                if options.max_seeds is not None and processed_count >= options.max_seeds:
                    manifest["entries"].append(
                        {
                            "frontier_key": frontier_key,
                            "seed_uri": str(seed.uri),
                            "status": "skipped",
                            "reason": "max-seeds-reached",
                        }
                    )
                    continue
                prior_status = processed_statuses.get(frontier_key)
                if not options.reprocess and prior_status == "processed":
                    manifest["entries"].append(
                        {
                            "frontier_key": frontier_key,
                            "seed_uri": str(seed.uri),
                            "status": "skipped",
                            "reason": "already-processed",
                        }
                    )
                    continue

                processed_count += 1
                if seed.wikidata_id:
                    filename = f"{seed.slug}__id.json"
                    execute_lookup(
                        seed,
                        lambda: lookup_by_id(seed.wikidata_id or "", options),
                        {
                            "frontier_key": frontier_key,
                            "search_type": "wikidata-id",
                            "search_value": seed.wikidata_id,
                        },
                        options,
                        responses_dir,
                        manifest,
                        errors,
                        filename,
                    )
                    payload_path = responses_dir / filename
                    if payload_path.exists():
                        payload = json.loads(payload_path.read_text(encoding="utf-8"))
                        discovered_frontier.extend(derive_frontier_from_payload(payload, source="wikidata-entity", exclude_keys={frontier_key}))
                    sleep_between_requests(options)
                    processed_statuses[frontier_key] = "processed"
                    continue

                if not seed.labels:
                    manifest["entries"].append(
                        {
                            "frontier_key": frontier_key,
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
                                "frontier_key": frontier_key,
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
                    filename = f"{seed.slug}__label_{language.replace('/', '-')}{suffix}.json"
                    execute_lookup(
                        seed,
                        lambda lv=label_value, lang=language: search_by_label(lv, lang, options),
                        {
                            "frontier_key": frontier_key,
                            "search_type": "label",
                            "search_value": label_value,
                            "search_language": language,
                        },
                        options,
                        responses_dir,
                        manifest,
                        errors,
                        filename,
                    )
                    payload_path = responses_dir / filename
                    if payload_path.exists():
                        payload = json.loads(payload_path.read_text(encoding="utf-8"))
                        discovered_frontier.extend(derive_frontier_from_payload(payload, source="wikidata-search", exclude_keys={frontier_key}))
                    sleep_between_requests(options)
                processed_statuses[frontier_key] = "processed"

            manifest["completed_at"] = datetime.now(UTC).isoformat()
            manifest["summary"] = {
                "seed_entities_seen": len(seeds),
                "seed_entities_attempted": processed_count,
                "entries_written": len(manifest["entries"]),
                "errors": len(errors),
            }
            write_json(run_dir / "manifest.json", manifest)
            overall_errors.extend(errors)
            discovered_frontier = merge_frontier_nodes(discovered_frontier)
            passes.append(
                {
                    "pass_index": pass_index,
                    "run_id": run_id,
                    "frontier_input": [serialize_crawl_node(node) for node in frontier_input],
                    "discovered_frontier": [serialize_crawl_node(node) for node in discovered_frontier],
                    "summary": manifest["summary"],
                }
            )
            next_frontier = merge_frontier_nodes(next_frontier + discovered_frontier)
            continue

        frontier_input = [node for node in merge_frontier_nodes(next_frontier) if options.reprocess or processed_statuses.get(node.key) != "processed"]
        if not frontier_input:
            break

        run_id = f"{crawl_id}-pass-{pass_index:02d}"
        run_dir = crawl_dir / f"pass-{pass_index:02d}"
        responses_dir = run_dir / "responses"
        manifest = build_frontier_pass_manifest(run_id, options, crawl_id, pass_index)
        discovered_frontier = []
        processed_count = 0
        errors = []

        for node in frontier_input:
            if options.max_runtime_seconds is not None and (time.monotonic() - started_monotonic) >= options.max_runtime_seconds:
                manifest["entries"].append(
                    {
                        "frontier_key": node.key,
                        "wikidata_id": node.wikidata_id,
                        "status": "skipped",
                        "reason": "max-runtime-reached",
                    }
                )
                continue
            if options.max_seeds is not None and processed_count >= options.max_seeds:
                manifest["entries"].append(
                    {
                        "frontier_key": node.key,
                        "wikidata_id": node.wikidata_id,
                        "status": "skipped",
                        "reason": "max-seeds-reached",
                    }
                )
                continue
            if not node.wikidata_id:
                manifest["entries"].append(
                    {
                        "frontier_key": node.key,
                        "status": "skipped",
                        "reason": "missing-wikidata-id",
                    }
                )
                continue

            processed_count += 1
            filename = f"{node.wikidata_id.lower()}__id.json"
            execute_frontier_lookup(
                node,
                lambda wikidata_id=node.wikidata_id: lookup_by_id(wikidata_id or "", options),
                {
                    "search_type": "wikidata-id",
                    "search_value": node.wikidata_id,
                },
                options,
                responses_dir,
                manifest,
                errors,
                filename,
            )
            payload_path = responses_dir / filename
            if payload_path.exists():
                payload = json.loads(payload_path.read_text(encoding="utf-8"))
                discovered_frontier.extend(derive_frontier_from_payload(payload, source="wikidata-entity", exclude_keys={node.key}))
            sleep_between_requests(options)
            processed_statuses[node.key] = "processed"

        manifest["completed_at"] = datetime.now(UTC).isoformat()
        manifest["summary"] = {
            "frontier_nodes_seen": len(frontier_input),
            "frontier_nodes_attempted": processed_count,
            "entries_written": len(manifest["entries"]),
            "errors": len(errors),
        }
        write_json(run_dir / "manifest.json", manifest)
        overall_errors.extend(errors)
        discovered_frontier = [node for node in merge_frontier_nodes(discovered_frontier) if options.reprocess or processed_statuses.get(node.key) != "processed"]
        passes.append(
            {
                "pass_index": pass_index,
                "run_id": run_id,
                "frontier_input": [serialize_crawl_node(node) for node in frontier_input],
                "discovered_frontier": [serialize_crawl_node(node) for node in discovered_frontier],
                "summary": manifest["summary"],
            }
        )
        next_frontier = discovered_frontier

    crawl_manifest = {
        "crawl_id": crawl_id,
        "source": "wikidata",
        "created_at": datetime.now(UTC).isoformat(),
        "seed_path": str(SEED_PATH.relative_to(SEED_PATH.parent.parent.parent)),
        "mode": "raw-crawl",
        "controls": {
            "max_runtime_seconds": options.max_runtime_seconds,
            "max_seeds": options.max_seeds,
            "sleep_min_seconds": options.sleep_min_seconds,
            "sleep_max_seconds": options.sleep_max_seconds,
            "request_timeout_seconds": options.request_timeout_seconds,
            "reprocess": options.reprocess,
            "only_seed": options.only_seed,
            "max_depth": options.max_depth,
        },
        "passes": passes,
        "completed_at": datetime.now(UTC).isoformat(),
        "summary": {
            "passes_written": len(passes),
            "errors": len(overall_errors),
        },
    }
    write_json(crawl_dir / "crawl.json", crawl_manifest)

    print(f"Wrote raw Wikidata crawl to {crawl_dir.relative_to(RAW_WIKIDATA_DIR.parent.parent)}")
    print(f"- Passes: {len(passes)}")
    print(f"- Errors: {len(overall_errors)}")
    if overall_errors:
        return 1
    return 0
