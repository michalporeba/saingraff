from __future__ import annotations

from dataclasses import asdict, dataclass, field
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
WIKIDATA_ITEM_PREFIX = "http://www.wikidata.org/entity/"
WIKIDATA_BATCH_LIMIT = 50

MUSIC_DESCRIPTION_TERMS = {
    "musician",
    "composer",
    "singer",
    "songwriter",
    "band",
    "musical group",
    "record label",
    "album",
    "song",
    "festival",
    "venue",
    "instrument",
    "genre",
    "music festival",
}
WALES_DESCRIPTION_TERMS = {
    "welsh",
    "wales",
    "cardiff",
    "caerdydd",
    "dolgellau",
    "cymru",
}
BLOCKED_QIDS = {
    "Q5",
    "Q1860",
    "Q6581097",
    "Q6581072",
}
MUSIC_EXPANSION_PROPERTIES = {
    "P86",
    "P106",
    "P1303",
    "P136",
    "P175",
    "P264",
    "P412",
    "P463",
}
WALES_EXPANSION_PROPERTIES = {
    "P17",
    "P19",
    "P20",
    "P27",
    "P131",
    "P159",
    "P276",
    "P495",
    "P740",
}
EXPANSION_PROPERTIES = MUSIC_EXPANSION_PROPERTIES | WALES_EXPANSION_PROPERTIES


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


@dataclass
class CandidateRecord:
    qid: str
    label: str | None
    description: str | None
    discovery_mode: str
    discovered_from: list[str] = field(default_factory=list)
    source_properties: list[str] = field(default_factory=list)
    query_terms: list[str] = field(default_factory=list)
    query_languages: list[str] = field(default_factory=list)
    search_ranks: list[int] = field(default_factory=list)
    music_relevance: str = "unknown"
    wales_relevance: str = "unknown"
    combined_relevance: str = "unknown"
    frontier_eligible: bool = False
    eligibility_reason: str = "insufficient-evidence"
    frontier_key: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "qid": self.qid,
            "label": self.label,
            "description": self.description,
            "discoveryMode": self.discovery_mode,
            "discoveredFrom": self.discovered_from,
            "sourceProperty": self.source_properties,
            "queryTerm": self.query_terms,
            "queryLanguage": self.query_languages,
            "searchRank": self.search_ranks,
            "musicRelevance": self.music_relevance,
            "walesRelevance": self.wales_relevance,
            "combinedRelevance": self.combined_relevance,
            "frontierEligible": self.frontier_eligible,
            "eligibilityReason": self.eligibility_reason,
            "frontierKey": self.frontier_key,
        }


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


def _normalize_text(value: str | None) -> str:
    return (value or "").strip().lower()


def _any_term_present(value: str | None, terms: set[str]) -> bool:
    haystack = _normalize_text(value)
    return any(term in haystack for term in terms)


def _claim_target_qid(mainsnak: dict[str, Any]) -> str | None:
    if mainsnak.get("datatype") != "wikibase-item":
        return None
    datavalue = mainsnak.get("datavalue", {})
    if not isinstance(datavalue, dict):
        return None
    value = datavalue.get("value", {})
    if not isinstance(value, dict):
        return None
    wikidata_id = value.get("id")
    if isinstance(wikidata_id, str) and wikidata_id.startswith("Q"):
        return wikidata_id
    return None


def _iter_claim_targets(entity_payload: dict[str, Any]) -> list[tuple[str, str]]:
    claims = entity_payload.get("claims", {})
    if not isinstance(claims, dict):
        return []
    targets: list[tuple[str, str]] = []
    for property_id, statements in claims.items():
        if not isinstance(statements, list):
            continue
        for statement in statements:
            if not isinstance(statement, dict):
                continue
            mainsnak = statement.get("mainsnak", {})
            if not isinstance(mainsnak, dict):
                continue
            target_qid = _claim_target_qid(mainsnak)
            if target_qid is not None:
                targets.append((property_id, target_qid))
    return targets


def _classify_combined_relevance(music_relevance: str, wales_relevance: str) -> str:
    if music_relevance == "yes" and wales_relevance == "yes":
        return "both"
    if music_relevance == "yes" and wales_relevance != "yes":
        return "music-only"
    if wales_relevance == "yes" and music_relevance != "yes":
        return "wales-only"
    if music_relevance == "no" and wales_relevance == "no":
        return "neither"
    return "unknown"


def _classify_search_hit_candidate(
    qid: str,
    label: str | None,
    description: str | None,
    *,
    seed_search: bool,
) -> tuple[str, str, str, bool, str]:
    if qid in BLOCKED_QIDS:
        return "no", "no", "neither", False, "blocked-qid"
    music_relevance = "yes" if _any_term_present(description, MUSIC_DESCRIPTION_TERMS) else "unknown"
    wales_relevance = "yes" if _any_term_present(description, WALES_DESCRIPTION_TERMS) else "unknown"
    combined = _classify_combined_relevance(music_relevance, wales_relevance)
    if seed_search:
        return music_relevance, wales_relevance, combined, True, "seed-search-qid"
    eligible = music_relevance == "yes" or wales_relevance == "yes"
    reason = "music-or-wales-signal" if eligible else "insufficient-evidence"
    return music_relevance, wales_relevance, combined, eligible, reason


def _classify_claim_link_candidate(property_id: str, qid: str) -> tuple[str, str, str, bool, str]:
    if qid in BLOCKED_QIDS:
        return "no", "no", "neither", False, "blocked-qid"
    music_relevance = "yes" if property_id in MUSIC_EXPANSION_PROPERTIES else "unknown"
    wales_relevance = "yes" if property_id in WALES_EXPANSION_PROPERTIES or qid == "Q25" else "unknown"
    combined = _classify_combined_relevance(music_relevance, wales_relevance)
    eligible = music_relevance == "yes" or wales_relevance == "yes"
    reason = f"allowlisted-property:{property_id}" if eligible else "non-allowlisted-property"
    return music_relevance, wales_relevance, combined, eligible, reason


def _classify_entity_payload(entity_payload: dict[str, Any], qid: str) -> tuple[str, str, str, bool, str]:
    if qid in BLOCKED_QIDS:
        return "no", "no", "neither", False, "blocked-qid"
    description_values: list[str] = []
    descriptions = entity_payload.get("descriptions", {})
    if isinstance(descriptions, dict):
        for item in descriptions.values():
            if isinstance(item, dict):
                value = item.get("value")
                if isinstance(value, str):
                    description_values.append(value)
    description_blob = " ".join(description_values)
    claim_targets = _iter_claim_targets(entity_payload)
    music_relevance = "yes" if _any_term_present(description_blob, MUSIC_DESCRIPTION_TERMS) or any(
        property_id in MUSIC_EXPANSION_PROPERTIES for property_id, _ in claim_targets
    ) else "unknown"
    wales_relevance = "yes" if _any_term_present(description_blob, WALES_DESCRIPTION_TERMS) or any(
        target_qid == "Q25" or property_id in WALES_EXPANSION_PROPERTIES for property_id, target_qid in claim_targets
    ) else "unknown"
    combined = _classify_combined_relevance(music_relevance, wales_relevance)
    eligible = music_relevance == "yes" or wales_relevance == "yes"
    reason = "entity-classified" if eligible else "insufficient-evidence"
    return music_relevance, wales_relevance, combined, eligible, reason


def _candidate_label_from_entity(entity_payload: dict[str, Any]) -> str | None:
    labels = entity_payload.get("labels", {})
    if not isinstance(labels, dict):
        return None
    for preferred_language in ("en", "cy"):
        label_data = labels.get(preferred_language)
        if isinstance(label_data, dict):
            value = label_data.get("value")
            if isinstance(value, str):
                return value
    for label_data in labels.values():
        if isinstance(label_data, dict):
            value = label_data.get("value")
            if isinstance(value, str):
                return value
    return None


def _candidate_description_from_entity(entity_payload: dict[str, Any]) -> str | None:
    descriptions = entity_payload.get("descriptions", {})
    if not isinstance(descriptions, dict):
        return None
    for preferred_language in ("en", "cy"):
        description_data = descriptions.get(preferred_language)
        if isinstance(description_data, dict):
            value = description_data.get("value")
            if isinstance(value, str):
                return value
    for description_data in descriptions.values():
        if isinstance(description_data, dict):
            value = description_data.get("value")
            if isinstance(value, str):
                return value
    return None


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


def lookup_by_ids(wikidata_ids: list[str], options: IngestOptions) -> tuple[dict[str, Any], float | None]:
    ids = [wikidata_id for wikidata_id in wikidata_ids if wikidata_id]
    return request_json(
        WIKIDATA_API,
        {
            "action": "wbgetentities",
            "format": "json",
            "ids": "|".join(ids),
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
    for candidate_state_path in sorted(RAW_WIKIDATA_CRAWLS_DIR.glob("*/pass-*/candidate-state.json")):
        try:
            candidate_state = json.loads(candidate_state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        candidates = candidate_state.get("candidates", [])
        if not isinstance(candidates, list):
            continue
        for candidate in candidates:
            if not isinstance(candidate, dict) or candidate.get("frontierEligible") is not True:
                continue
            frontier_key = candidate.get("frontierKey")
            qid = candidate.get("qid")
            if not isinstance(frontier_key, str) or not isinstance(qid, str):
                continue
            label = candidate.get("label")
            nodes.append(
                CrawlNode(
                    key=frontier_key,
                    wikidata_id=qid,
                    seed_uri=None,
                    label=label if isinstance(label, str) else None,
                    language=None,
                    source="candidate-state",
                )
            )
    return merge_frontier_nodes(nodes)


def merge_candidate_records(records: list[CandidateRecord]) -> list[CandidateRecord]:
    merged: dict[str, CandidateRecord] = {}
    for record in records:
        if record.qid not in merged:
            merged[record.qid] = record
            continue
        current = merged[record.qid]
        current.label = current.label or record.label
        current.description = current.description or record.description
        current.discovery_mode = current.discovery_mode or record.discovery_mode
        current.discovered_from = sorted(set(current.discovered_from + record.discovered_from))
        current.source_properties = sorted(set(current.source_properties + record.source_properties))
        current.query_terms = sorted(set(current.query_terms + record.query_terms))
        current.query_languages = sorted(set(current.query_languages + record.query_languages))
        current.search_ranks = sorted(set(current.search_ranks + record.search_ranks))
        if current.music_relevance != "yes":
            current.music_relevance = record.music_relevance if record.music_relevance == "yes" else current.music_relevance
        if current.wales_relevance != "yes":
            current.wales_relevance = record.wales_relevance if record.wales_relevance == "yes" else current.wales_relevance
        current.combined_relevance = _classify_combined_relevance(current.music_relevance, current.wales_relevance)
        if record.frontier_eligible:
            current.frontier_eligible = True
            current.eligibility_reason = record.eligibility_reason
            current.frontier_key = current.frontier_key or record.frontier_key
    return [merged[qid] for qid in sorted(merged)]


def candidate_records_to_frontier(records: list[CandidateRecord], processed_statuses: dict[str, str], reprocess: bool) -> list[CrawlNode]:
    nodes: list[CrawlNode] = []
    for record in merge_candidate_records(records):
        if not record.frontier_eligible or not record.frontier_key:
            continue
        if not reprocess and processed_statuses.get(record.frontier_key) == "processed":
            continue
        nodes.append(
            CrawlNode(
                key=record.frontier_key,
                wikidata_id=record.qid,
                seed_uri=None,
                label=record.label,
                language=None,
                source="candidate-state",
            )
        )
    return merge_frontier_nodes(nodes)


def relevance_summary(records: list[CandidateRecord]) -> dict[str, int]:
    summary = {
        "both": 0,
        "music-only": 0,
        "wales-only": 0,
        "neither": 0,
        "unknown": 0,
        "frontier_eligible": 0,
        "frontier_rejected": 0,
    }
    for record in merge_candidate_records(records):
        summary[record.combined_relevance] = summary.get(record.combined_relevance, 0) + 1
        if record.frontier_eligible:
            summary["frontier_eligible"] += 1
        else:
            summary["frontier_rejected"] += 1
    return summary


def write_candidate_state(path: Path, *, run_id: str, pass_index: int, candidates: list[CandidateRecord]) -> dict[str, Any]:
    merged = merge_candidate_records(candidates)
    payload = {
        "run_id": run_id,
        "crawl_depth": pass_index,
        "created_at": datetime.now(UTC).isoformat(),
        "candidates": [candidate.to_dict() for candidate in merged],
        "summary": relevance_summary(merged),
    }
    write_json(path, payload)
    return payload


def discover_search_hit_candidates(
    payload: dict[str, Any],
    *,
    discovered_from: str,
    query_term: str,
    query_language: str | None,
    seed_search: bool,
    exclude_keys: set[str] | None = None,
) -> list[CandidateRecord]:
    exclude = exclude_keys or set()
    candidates: list[CandidateRecord] = []
    for index, result in enumerate(payload.get("search", []), start=1):
        if not isinstance(result, dict):
            continue
        qid = result.get("id")
        if not isinstance(qid, str) or not qid.startswith("Q"):
            continue
        frontier_key = f"wikidata:{qid}"
        if frontier_key in exclude:
            continue
        label = result.get("label")
        description = result.get("description")
        music_relevance, wales_relevance, combined_relevance, frontier_eligible, eligibility_reason = _classify_search_hit_candidate(
            qid,
            label if isinstance(label, str) else None,
            description if isinstance(description, str) else None,
            seed_search=seed_search,
        )
        candidates.append(
            CandidateRecord(
                qid=qid,
                label=label if isinstance(label, str) else None,
                description=description if isinstance(description, str) else None,
                discovery_mode="search-hit",
                discovered_from=[discovered_from],
                query_terms=[query_term],
                query_languages=[query_language] if query_language else [],
                search_ranks=[index],
                music_relevance=music_relevance,
                wales_relevance=wales_relevance,
                combined_relevance=combined_relevance,
                frontier_eligible=frontier_eligible,
                eligibility_reason=eligibility_reason,
                frontier_key=frontier_key if frontier_eligible else None,
            )
        )
    return candidates


def discover_claim_link_candidates(
    payload: dict[str, Any],
    *,
    discovered_from: str,
    exclude_keys: set[str] | None = None,
) -> list[CandidateRecord]:
    exclude = exclude_keys or set()
    candidates: list[CandidateRecord] = []
    entities = payload.get("entities", {})
    if not isinstance(entities, dict):
        return candidates
    for entity in entities.values():
        if not isinstance(entity, dict):
            continue
        for property_id, qid in _iter_claim_targets(entity):
            frontier_key = f"wikidata:{qid}"
            if frontier_key in exclude or property_id not in EXPANSION_PROPERTIES:
                continue
            music_relevance, wales_relevance, combined_relevance, frontier_eligible, eligibility_reason = _classify_claim_link_candidate(
                property_id,
                qid,
            )
            candidates.append(
                CandidateRecord(
                    qid=qid,
                    label=None,
                    description=None,
                    discovery_mode="claim-link",
                    discovered_from=[discovered_from],
                    source_properties=[property_id],
                    music_relevance=music_relevance,
                    wales_relevance=wales_relevance,
                    combined_relevance=combined_relevance,
                    frontier_eligible=frontier_eligible,
                    eligibility_reason=eligibility_reason,
                    frontier_key=frontier_key if frontier_eligible else None,
                )
            )
    return candidates


def _apply_entity_payload_to_candidate(record: CandidateRecord, entity_payload: dict[str, Any]) -> None:
    resolved_label = _candidate_label_from_entity(entity_payload)
    resolved_description = _candidate_description_from_entity(entity_payload)
    record.label = record.label or resolved_label
    record.description = record.description or resolved_description

    music_relevance, wales_relevance, combined_relevance, frontier_eligible, eligibility_reason = _classify_entity_payload(
        entity_payload,
        record.qid,
    )
    if record.music_relevance != "yes" and music_relevance == "yes":
        record.music_relevance = "yes"
    if record.wales_relevance != "yes" and wales_relevance == "yes":
        record.wales_relevance = "yes"
    record.combined_relevance = _classify_combined_relevance(record.music_relevance, record.wales_relevance)
    if not record.frontier_eligible and frontier_eligible:
        record.frontier_eligible = True
        record.eligibility_reason = eligibility_reason
        record.frontier_key = record.frontier_key or f"wikidata:{record.qid}"


def _chunked(items: list[str], size: int) -> list[list[str]]:
    return [items[index : index + size] for index in range(0, len(items), size)]


def enrich_candidate_records(
    candidate_records: list[CandidateRecord],
    *,
    options: CrawlOptions,
    responses_dir: Path,
    manifest: dict[str, Any],
    errors: list[str],
) -> None:
    merged = merge_candidate_records(candidate_records)
    pending_qids = sorted(
        {
            record.qid
            for record in merged
            if (record.label is None or record.description is None)
        }
    )
    if not pending_qids:
        return

    ingest_options = IngestOptions(
        max_runtime_seconds=None,
        max_seeds=None,
        sleep_min_seconds=options.sleep_min_seconds,
        sleep_max_seconds=options.sleep_max_seconds,
        request_timeout_seconds=options.request_timeout_seconds,
        reprocess=options.reprocess,
        only_seed=options.only_seed,
    )
    by_qid = {record.qid: record for record in merged}
    for batch_index, batch_qids in enumerate(_chunked(pending_qids, WIKIDATA_BATCH_LIMIT), start=1):
        request_started = time.monotonic()
        filename = f"enrichment-{batch_index:03d}.json"
        try:
            payload, _ = lookup_by_ids(batch_qids, ingest_options)
            elapsed = round(time.monotonic() - request_started, 3)
            write_json(responses_dir / filename, payload)
            manifest["entries"].append(
                {
                    "status": "processed",
                    "filename": f"responses/{filename}",
                    "outcome": outcome_type(payload),
                    "request_elapsed_seconds": elapsed,
                    "search_type": "candidate-enrichment",
                    "search_value": "|".join(batch_qids),
                    "enriched_qids": batch_qids,
                }
            )
            entities = payload.get("entities", {})
            if isinstance(entities, dict):
                for qid, entity in entities.items():
                    record = by_qid.get(qid)
                    if record is None or not isinstance(entity, dict):
                        continue
                    _apply_entity_payload_to_candidate(record, entity)
        except RequestFailure as exc:
            elapsed = round(time.monotonic() - request_started, 3)
            entry = {
                "status": "error",
                "request_elapsed_seconds": elapsed,
                "error": str(exc.cause),
                "search_type": "candidate-enrichment",
                "search_value": "|".join(batch_qids),
                "enriched_qids": batch_qids,
            }
            if exc.retry_after_seconds is not None:
                entry["retry_after_seconds"] = exc.retry_after_seconds
                time.sleep(exc.retry_after_seconds)
            manifest["entries"].append(entry)
            errors.append(f"candidate-enrichment:{'|'.join(batch_qids)}: {exc.cause}")
        sleep_between_requests(ingest_options)


def classify_entity_frontier_node(node: CrawlNode, payload: dict[str, Any]) -> CandidateRecord | None:
    entities = payload.get("entities", {})
    if not isinstance(entities, dict) or not node.wikidata_id:
        return None
    entity = entities.get(node.wikidata_id)
    if not isinstance(entity, dict):
        return None
    music_relevance, wales_relevance, combined_relevance, frontier_eligible, eligibility_reason = _classify_entity_payload(entity, node.wikidata_id)
    return CandidateRecord(
        qid=node.wikidata_id,
        label=_candidate_label_from_entity(entity) or node.label,
        description=_candidate_description_from_entity(entity),
        discovery_mode="entity-self",
        discovered_from=[node.key],
        music_relevance=music_relevance,
        wales_relevance=wales_relevance,
        combined_relevance=combined_relevance,
        frontier_eligible=frontier_eligible,
        eligibility_reason=eligibility_reason,
        frontier_key=node.key if frontier_eligible else None,
    )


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
            candidate_records: list[CandidateRecord] = []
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
                        record = classify_entity_frontier_node(seed_to_frontier_node(seed), payload)
                        if record is not None:
                            candidate_records.append(record)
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
                        candidate_records.extend(
                            discover_search_hit_candidates(
                                payload,
                                discovered_from=frontier_key,
                                query_term=label_value,
                                query_language=language,
                                seed_search=True,
                                exclude_keys={frontier_key},
                            )
                        )
                    sleep_between_requests(options)
                processed_statuses[frontier_key] = "processed"

            manifest["completed_at"] = datetime.now(UTC).isoformat()
            enrich_candidate_records(
                candidate_records,
                options=options,
                responses_dir=responses_dir,
                manifest=manifest,
                errors=errors,
            )
            manifest["summary"] = {
                "seed_entities_seen": len(seeds),
                "seed_entities_attempted": processed_count,
                "entries_written": len(manifest["entries"]),
                "errors": len(errors),
            }
            write_json(run_dir / "manifest.json", manifest)
            overall_errors.extend(errors)
            candidate_state = write_candidate_state(run_dir / "candidate-state.json", run_id=run_id, pass_index=pass_index, candidates=candidate_records)
            discovered_frontier = candidate_records_to_frontier(candidate_records, processed_statuses, options.reprocess)
            passes.append(
                {
                    "pass_index": pass_index,
                    "run_id": run_id,
                    "frontier_input": [serialize_crawl_node(node) for node in frontier_input],
                    "discovered_frontier": [serialize_crawl_node(node) for node in discovered_frontier],
                    "summary": manifest["summary"],
                    "candidate_summary": candidate_state["summary"],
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
        candidate_records = []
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
                self_record = classify_entity_frontier_node(node, payload)
                if self_record is not None:
                    candidate_records.append(self_record)
                candidate_records.extend(
                    discover_claim_link_candidates(
                        payload,
                        discovered_from=node.key,
                        exclude_keys={node.key},
                    )
                )
            sleep_between_requests(options)
            processed_statuses[node.key] = "processed"

        manifest["completed_at"] = datetime.now(UTC).isoformat()
        enrich_candidate_records(
            candidate_records,
            options=options,
            responses_dir=responses_dir,
            manifest=manifest,
            errors=errors,
        )
        manifest["summary"] = {
            "frontier_nodes_seen": len(frontier_input),
            "frontier_nodes_attempted": processed_count,
            "entries_written": len(manifest["entries"]),
            "errors": len(errors),
        }
        write_json(run_dir / "manifest.json", manifest)
        overall_errors.extend(errors)
        candidate_state = write_candidate_state(run_dir / "candidate-state.json", run_id=run_id, pass_index=pass_index, candidates=candidate_records)
        discovered_frontier = candidate_records_to_frontier(candidate_records, processed_statuses, options.reprocess)
        passes.append(
            {
                "pass_index": pass_index,
                "run_id": run_id,
                "frontier_input": [serialize_crawl_node(node) for node in frontier_input],
                "discovered_frontier": [serialize_crawl_node(node) for node in discovered_frontier],
                "summary": manifest["summary"],
                "candidate_summary": candidate_state["summary"],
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
            "both": sum(crawl_pass.get("candidate_summary", {}).get("both", 0) for crawl_pass in passes),
            "music-only": sum(crawl_pass.get("candidate_summary", {}).get("music-only", 0) for crawl_pass in passes),
            "wales-only": sum(crawl_pass.get("candidate_summary", {}).get("wales-only", 0) for crawl_pass in passes),
            "neither": sum(crawl_pass.get("candidate_summary", {}).get("neither", 0) for crawl_pass in passes),
            "unknown": sum(crawl_pass.get("candidate_summary", {}).get("unknown", 0) for crawl_pass in passes),
            "frontier_eligible": sum(crawl_pass.get("candidate_summary", {}).get("frontier_eligible", 0) for crawl_pass in passes),
            "frontier_rejected": sum(crawl_pass.get("candidate_summary", {}).get("frontier_rejected", 0) for crawl_pass in passes),
        },
    }
    write_json(crawl_dir / "crawl.json", crawl_manifest)

    print(f"Wrote raw Wikidata crawl to {crawl_dir.relative_to(RAW_WIKIDATA_DIR.parent.parent)}")
    print(f"- Passes: {len(passes)}")
    print(f"- Errors: {len(overall_errors)}")
    if overall_errors:
        return 1
    return 0
