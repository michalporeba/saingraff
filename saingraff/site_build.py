from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import json
from pathlib import Path
import shutil
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape
from rdflib import Graph, Literal, RDF, RDFS, URIRef

from saingraff.common import ROOT, SG, SGP


DOMAIN_GRAPH_PATH = ROOT / "data" / "graph" / "saingraff.ttl"
PROCESS_GRAPH_PATH = ROOT / "data" / "graph" / "saingraff-process.ttl"
SITE_DIR = ROOT / "site"
TEMPLATE_DIR = ROOT / "saingraff" / "site_templates"
ASSET_DIR = ROOT / "saingraff" / "site_assets"
LOCAL_ENTITY_PREFIX = "https://saingraff.org/entity/"


@dataclass(frozen=True)
class SiteBuildOptions:
    output_dir: Path = SITE_DIR


@dataclass(frozen=True)
class EntityRecord:
    uri: str
    slug: str
    label: str
    type_labels: list[str]
    type_slugs: list[str]
    summary: str | None
    statements: list[dict[str, Any]]
    process_statements: list[dict[str, Any]]


def _env() -> Environment:
    return Environment(
        loader=FileSystemLoader(TEMPLATE_DIR),
        autoescape=select_autoescape(["html"]),
    )


def _load_graph(path: Path) -> Graph:
    graph = Graph()
    graph.parse(path, format="turtle")
    return graph


def _slug_from_uri(uri: str) -> str:
    return uri.rstrip("/").rsplit("/", 1)[-1]


def _local_name(uri: str) -> str:
    if "#" in uri:
        return uri.rsplit("#", 1)[-1]
    return uri.rstrip("/").rsplit("/", 1)[-1]


def _slugify_name(value: str) -> str:
    chars: list[str] = []
    for index, char in enumerate(value):
        if char.isupper() and index > 0 and chars and chars[-1] != "-":
            chars.append("-")
        if char.isalnum():
            chars.append(char.lower())
        elif char in {" ", "_", "-"} and (not chars or chars[-1] != "-"):
            chars.append("-")
    return "".join(chars).strip("-")


def _type_label(type_uri: URIRef) -> str:
    local = _local_name(str(type_uri))
    words: list[str] = []
    token = []
    for char in local:
        if token and char.isupper():
            words.append("".join(token))
            token = [char]
        else:
            token.append(char)
    if token:
        words.append("".join(token))
    return " ".join(words)


def _local_label(graph: Graph, uri: URIRef) -> str:
    for label in graph.objects(uri, RDFS.label):
        if isinstance(label, Literal):
            return str(label)
    return _slug_from_uri(str(uri))


def _predicate_label(predicate: URIRef) -> str:
    uri = str(predicate)
    if uri == str(RDF.type):
        return "type"
    if uri == str(RDFS.label):
        return "label"
    if uri == str(RDFS.comment):
        return "comment"
    if uri.startswith(str(SG)):
        return _type_label(predicate)
    return _local_name(uri)


def _value_data(domain_graph: Graph, value: Any) -> dict[str, Any]:
    if isinstance(value, Literal):
        text = str(value)
        suffix = []
        if value.language:
            suffix.append(f"@{value.language}")
        if value.datatype:
            suffix.append(_slug_from_uri(str(value.datatype)))
        return {
            "kind": "literal",
            "text": text,
            "suffix": " ".join(suffix),
            "href": None,
            "local": False,
        }
    if isinstance(value, URIRef):
        uri = str(value)
        if uri.startswith(LOCAL_ENTITY_PREFIX):
            return {
                "kind": "uri",
                "text": _local_label(domain_graph, value),
                "suffix": None,
                "href": f"/entities/{_slug_from_uri(uri)}.html",
                "local": True,
            }
        if uri.startswith(str(SG)):
            return {
                "kind": "uri",
                "text": _type_label(value),
                "suffix": None,
                "href": None,
                "local": False,
            }
        if uri.startswith(str(SGP)) or uri in {str(RDF.type), str(RDFS.label), str(RDFS.comment)}:
            return {
                "kind": "uri",
                "text": _predicate_label(value),
                "suffix": None,
                "href": None,
                "local": False,
            }
        label = _local_label(domain_graph, value)
        return {
            "kind": "uri",
            "text": label,
            "suffix": uri,
            "href": uri if uri.startswith("http") else None,
            "local": False,
        }
    return {
        "kind": "other",
        "text": str(value),
        "suffix": None,
        "href": None,
        "local": False,
    }


def _statement_rows(graph: Graph, subject: URIRef) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for predicate, obj in sorted(graph.predicate_objects(subject), key=lambda item: (str(item[0]), str(item[1]))):
        rows.append(
            {
                "predicate_uri": str(predicate),
                "predicate_label": _predicate_label(predicate),
                "value": _value_data(graph, obj),
            }
        )
    return rows


def _process_rows(process_graph: Graph, domain_graph: Graph, entity_uri: URIRef) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for subject, predicate, obj in process_graph.triples((entity_uri, None, None)):
        key = (str(subject), str(predicate), str(obj))
        if key in seen:
            continue
        seen.add(key)
        rows.append(
            {
                "subject": _value_data(domain_graph, subject),
                "predicate_label": _predicate_label(predicate),
                "predicate_uri": str(predicate),
                "object": _value_data(domain_graph, obj),
            }
        )
    for subject, predicate, obj in process_graph.triples((None, None, entity_uri)):
        key = (str(subject), str(predicate), str(obj))
        if key in seen:
            continue
        seen.add(key)
        rows.append(
            {
                "subject": _value_data(domain_graph, subject),
                "predicate_label": _predicate_label(predicate),
                "predicate_uri": str(predicate),
                "object": _value_data(domain_graph, obj),
            }
        )
    return sorted(rows, key=lambda row: (row["predicate_label"], row["subject"]["text"], row["object"]["text"]))


def _entity_records(domain_graph: Graph, process_graph: Graph) -> list[EntityRecord]:
    records: list[EntityRecord] = []
    for subject in sorted(
        {s for s in domain_graph.subjects(RDF.type, None) if isinstance(s, URIRef) and str(s).startswith(LOCAL_ENTITY_PREFIX)},
        key=str,
    ):
        uri = str(subject)
        labels = [str(label) for label in domain_graph.objects(subject, RDFS.label) if isinstance(label, Literal)]
        label = labels[0] if labels else _slug_from_uri(uri)
        types = [
            obj for obj in domain_graph.objects(subject, RDF.type)
            if isinstance(obj, URIRef) and str(obj).startswith(str(SG)) and obj != SG.ExternalResource
        ]
        type_labels = [_type_label(type_uri) for type_uri in types]
        type_slugs = [_slugify_name(_local_name(str(type_uri))) for type_uri in types]
        summary = next((str(obj) for obj in domain_graph.objects(subject, RDFS.comment) if isinstance(obj, Literal)), None)
        records.append(
            EntityRecord(
                uri=uri,
                slug=_slug_from_uri(uri),
                label=label,
                type_labels=type_labels,
                type_slugs=type_slugs,
                summary=summary,
                statements=_statement_rows(domain_graph, subject),
                process_statements=_process_rows(process_graph, domain_graph, subject),
            )
        )
    return records


def _type_indexes(records: list[EntityRecord]) -> list[dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = {}
    for record in records:
        for type_label, type_slug in zip(record.type_labels, record.type_slugs, strict=True):
            entry = grouped.setdefault(type_slug, {"slug": type_slug, "label": type_label, "entities": []})
            entry["entities"].append(record)
    indexes = list(grouped.values())
    for entry in indexes:
        entry["entities"] = sorted(entry["entities"], key=lambda record: record.label)
    return sorted(indexes, key=lambda entry: entry["label"])


def _graph_json(domain_graph: Graph) -> dict[str, Any]:
    nodes: dict[str, dict[str, Any]] = {}
    edges: list[dict[str, Any]] = []
    for subject in sorted({s for s in domain_graph.subjects(RDF.type, None) if isinstance(s, URIRef)}, key=str):
        if not str(subject).startswith(LOCAL_ENTITY_PREFIX) and (
            subject not in set(domain_graph.subjects(RDF.type, SG.ExternalResource))
        ):
            continue
        node_id = str(subject)
        label = _local_label(domain_graph, subject)
        types = [
            _type_label(type_uri)
            for type_uri in domain_graph.objects(subject, RDF.type)
            if isinstance(type_uri, URIRef) and str(type_uri).startswith(str(SG))
        ]
        is_external = SG.ExternalResource in set(domain_graph.objects(subject, RDF.type))
        nodes[node_id] = {
            "id": node_id,
            "label": label,
            "types": types,
            "page_url": f"/entities/{_slug_from_uri(node_id)}.html" if node_id.startswith(LOCAL_ENTITY_PREFIX) else None,
            "external": is_external,
        }
    for subject, predicate, obj in domain_graph:
        if not isinstance(subject, URIRef) or not isinstance(obj, URIRef):
            continue
        if str(predicate) == str(RDF.type):
            continue
        if not str(predicate).startswith(str(SG)):
            continue
        if str(subject) not in nodes or str(obj) not in nodes:
            continue
        edges.append(
            {
                "source": str(subject),
                "target": str(obj),
                "label": _predicate_label(predicate),
            }
        )
    return {"nodes": list(nodes.values()), "edges": edges}


def _site_counts(type_indexes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"label": entry["label"], "slug": entry["slug"], "count": len(entry["entities"])} for entry in type_indexes]


def _copy_assets(output_dir: Path) -> None:
    assets_output = output_dir / "assets"
    assets_output.mkdir(parents=True, exist_ok=True)
    for asset in ASSET_DIR.iterdir():
        if asset.is_file():
            shutil.copy2(asset, assets_output / asset.name)


def _write_html(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def run_site_build(options: SiteBuildOptions) -> int:
    if not DOMAIN_GRAPH_PATH.exists():
        print("Missing domain graph. Run graph build first.")
        return 1
    output_dir = options.output_dir
    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    domain_graph = _load_graph(DOMAIN_GRAPH_PATH)
    process_graph = _load_graph(PROCESS_GRAPH_PATH) if PROCESS_GRAPH_PATH.exists() else Graph()
    records = _entity_records(domain_graph, process_graph)
    type_indexes = _type_indexes(records)
    graph_payload = _graph_json(domain_graph)

    _copy_assets(output_dir)
    (output_dir / "assets" / "graph.json").write_text(json.dumps(graph_payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    env = _env()
    navigation = [{"label": "Home", "href": "/"}, {"label": "Graph", "href": "/graph/"}]
    for entry in type_indexes:
        navigation.append({"label": entry["label"], "href": f"/types/{entry['slug']}.html"})

    index_template = env.get_template("index.html")
    _write_html(
        output_dir / "index.html",
        index_template.render(
            title="SainGraff",
            navigation=navigation,
            counts=_site_counts(type_indexes),
            recent_entities=sorted(records, key=lambda record: record.label)[:12],
        ),
    )

    type_template = env.get_template("type.html")
    for entry in type_indexes:
        _write_html(
            output_dir / "types" / f"{entry['slug']}.html",
            type_template.render(
                title=entry["label"],
                navigation=navigation,
                type_entry=entry,
            ),
        )

    entity_template = env.get_template("entity.html")
    for record in records:
        _write_html(
            output_dir / "entities" / f"{record.slug}.html",
            entity_template.render(
                title=record.label,
                navigation=navigation,
                entity=record,
            ),
        )

    graph_template = env.get_template("graph.html")
    _write_html(
        output_dir / "graph" / "index.html",
        graph_template.render(
            title="Graph Explorer",
            navigation=navigation,
            type_filters=[entry["label"] for entry in type_indexes],
            body_class="graph-mode",
            main_class="graph-main",
        ),
    )

    print(f"Wrote static review site to {output_dir.relative_to(ROOT)}")
    print(f"- Entity pages: {len(records)}")
    print(f"- Type pages: {len(type_indexes)}")
    print(f"- Graph nodes: {len(graph_payload['nodes'])}")
    print(f"- Graph edges: {len(graph_payload['edges'])}")
    return 0
