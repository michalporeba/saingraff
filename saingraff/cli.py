from __future__ import annotations

import argparse

from saingraff.graph_build import GraphBuildOptions, run_graph_build
from saingraff.ingest_wikidata_raw import CrawlOptions, IngestOptions, run_crawl, run_ingestion
from saingraff.review_candidates import (
    accept_candidate,
    defer_candidate,
    review_candidates_interactive,
    list_candidates,
    reject_candidate,
    show_candidate,
)
from saingraff.site_build import SiteBuildOptions, run_site_build
from saingraff.stage_wikidata import StageOptions, run_stage
from saingraff.validate import run_validation


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="saingraff")
    subparsers = parser.add_subparsers(dest="command", required=True)

    validate_parser = subparsers.add_parser("validate", help="Validate ontology and seed RDF.")
    validate_parser.set_defaults(func=lambda _args: run_validation())

    ingest_parser = subparsers.add_parser("ingest", help="Run source acquisition commands.")
    ingest_subparsers = ingest_parser.add_subparsers(dest="source", required=True)

    wikidata_parser = ingest_subparsers.add_parser("wikidata", help="Wikidata-related ingestion commands.")
    wikidata_subparsers = wikidata_parser.add_subparsers(dest="mode", required=True)

    raw_parser = wikidata_subparsers.add_parser("raw", help="Acquire raw Wikidata search payloads.")
    raw_parser.add_argument("--max-runtime-seconds", type=float, default=None)
    raw_parser.add_argument("--max-seeds", type=int, default=None)
    raw_parser.add_argument("--sleep-min-seconds", type=float, default=0.5)
    raw_parser.add_argument("--sleep-max-seconds", type=float, default=1.5)
    raw_parser.add_argument("--request-timeout-seconds", type=float, default=30.0)
    raw_parser.add_argument("--only-seed", default=None, help="Seed URI or slug to process.")
    raw_parser.add_argument("--reprocess", action="store_true", help="Reprocess seeds even if prior manifests show them as processed.")
    raw_parser.set_defaults(func=run_wikidata_raw)

    crawl_parser = wikidata_subparsers.add_parser("crawl", help="Run iterative raw Wikidata crawling from seeds and discovered frontier nodes.")
    crawl_parser.add_argument("--max-depth", type=int, default=1)
    crawl_parser.add_argument("--max-runtime-seconds", type=float, default=None)
    crawl_parser.add_argument("--max-seeds", type=int, default=None)
    crawl_parser.add_argument("--sleep-min-seconds", type=float, default=0.5)
    crawl_parser.add_argument("--sleep-max-seconds", type=float, default=1.5)
    crawl_parser.add_argument("--request-timeout-seconds", type=float, default=30.0)
    crawl_parser.add_argument("--only-seed", default=None, help="Seed URI or slug to process.")
    crawl_parser.add_argument("--reprocess", action="store_true", help="Reprocess frontier nodes even if prior manifests show them as processed.")
    crawl_parser.set_defaults(func=run_wikidata_crawl)

    stage_parser = subparsers.add_parser("stage", help="Run source normalization commands.")
    stage_subparsers = stage_parser.add_subparsers(dest="stage_source", required=True)

    stage_wikidata_parser = stage_subparsers.add_parser("wikidata", help="Normalize raw Wikidata runs into staging RDF.")
    stage_wikidata_parser.add_argument("--run-id", default=None, help="Specific raw run ID to stage.")
    stage_wikidata_parser.add_argument("--latest", action="store_true", help="Stage the latest raw run.")
    stage_wikidata_parser.add_argument("--all", action="store_true", dest="all_runs", help="Stage all raw runs.")
    stage_wikidata_parser.set_defaults(func=run_wikidata_stage)

    graph_parser = subparsers.add_parser("graph", help="Run canonical graph assembly commands.")
    graph_subparsers = graph_parser.add_subparsers(dest="graph_command", required=True)

    graph_build_parser = graph_subparsers.add_parser("build", help="Build the canonical graph from seed and staging data.")
    graph_build_parser.add_argument("--all-staging", action="store_true", help="Use all available staging files.")
    graph_build_parser.set_defaults(func=run_graph_build_command)

    review_parser = subparsers.add_parser("review", help="Review and curate discovered candidates.")
    review_subparsers = review_parser.add_subparsers(dest="review_command", required=True)

    review_candidates_parser = review_subparsers.add_parser("candidates", help="Candidate review commands.")
    review_candidates_parser.set_defaults(func=run_review_candidates_interactive)
    review_candidates_subparsers = review_candidates_parser.add_subparsers(dest="review_candidates_command", required=False)

    review_list_parser = review_candidates_subparsers.add_parser("list", help="List reviewable candidates.")
    review_list_parser.add_argument("--include-deferred", action="store_true", help="Include deferred candidates in the output.")
    review_list_parser.add_argument("--include-decided", action="store_true", help="Include accepted and rejected candidates in the output.")
    review_list_parser.set_defaults(func=run_review_candidates_list)

    review_show_parser = review_candidates_subparsers.add_parser("show", help="Show details for one staged candidate.")
    review_show_parser.add_argument("--candidate", required=True, help="Candidate URI or Wikidata QID.")
    review_show_parser.set_defaults(func=run_review_candidates_show)

    review_accept_parser = review_candidates_subparsers.add_parser("accept", help="Accept a staged candidate into the canonical graph.")
    review_accept_parser.add_argument("--candidate", required=True, help="Candidate URI or Wikidata QID.")
    review_accept_parser.add_argument("--slug", required=True, help="Canonical entity slug to create under https://saingraff.org/entity/.")
    review_accept_parser.add_argument("--type", required=True, help="Canonical sg: type, for example PersonArtist or Place.")
    review_accept_parser.add_argument("--label", default=None, help="Override the label copied from staging.")
    review_accept_parser.add_argument("--note", default=None, help="Short curation note to record with the decision.")
    review_accept_parser.set_defaults(func=run_review_candidates_accept)

    review_reject_parser = review_candidates_subparsers.add_parser("reject", help="Reject a staged candidate.")
    review_reject_parser.add_argument("--candidate", required=True, help="Candidate URI or Wikidata QID.")
    review_reject_parser.add_argument("--note", default=None, help="Short reason for rejecting the candidate.")
    review_reject_parser.set_defaults(func=run_review_candidates_reject)

    review_defer_parser = review_candidates_subparsers.add_parser("defer", help="Defer a staged candidate for later review.")
    review_defer_parser.add_argument("--candidate", required=True, help="Candidate URI or Wikidata QID.")
    review_defer_parser.add_argument("--note", default=None, help="Short reason for deferring the candidate.")
    review_defer_parser.set_defaults(func=run_review_candidates_defer)

    site_parser = subparsers.add_parser("site", help="Run static site generation commands.")
    site_subparsers = site_parser.add_subparsers(dest="site_command", required=True)

    site_build_parser = site_subparsers.add_parser("build", help="Build the static review site from the current graph files.")
    site_build_parser.set_defaults(func=run_site_build_command)

    return parser


def run_wikidata_raw(args: argparse.Namespace) -> int:
    options = IngestOptions(
        max_runtime_seconds=args.max_runtime_seconds,
        max_seeds=args.max_seeds,
        sleep_min_seconds=args.sleep_min_seconds,
        sleep_max_seconds=args.sleep_max_seconds,
        request_timeout_seconds=args.request_timeout_seconds,
        reprocess=args.reprocess,
        only_seed=args.only_seed,
    )
    return run_ingestion(options)


def run_wikidata_stage(args: argparse.Namespace) -> int:
    options = StageOptions(
        run_id=args.run_id,
        latest=args.latest,
        all_runs=args.all_runs,
    )
    return run_stage(options)


def run_wikidata_crawl(args: argparse.Namespace) -> int:
    options = CrawlOptions(
        max_runtime_seconds=args.max_runtime_seconds,
        max_seeds=args.max_seeds,
        sleep_min_seconds=args.sleep_min_seconds,
        sleep_max_seconds=args.sleep_max_seconds,
        request_timeout_seconds=args.request_timeout_seconds,
        reprocess=args.reprocess,
        only_seed=args.only_seed,
        max_depth=args.max_depth,
    )
    return run_crawl(options)


def run_graph_build_command(args: argparse.Namespace) -> int:
    options = GraphBuildOptions(all_staging=args.all_staging)
    return run_graph_build(options)


def run_review_candidates_list(args: argparse.Namespace) -> int:
    return list_candidates(include_deferred=args.include_deferred, include_decided=args.include_decided)


def run_review_candidates_interactive(args: argparse.Namespace) -> int:
    return review_candidates_interactive()


def run_review_candidates_show(args: argparse.Namespace) -> int:
    return show_candidate(args.candidate)


def run_review_candidates_accept(args: argparse.Namespace) -> int:
    return accept_candidate(
        identifier=args.candidate,
        slug=args.slug,
        type_name=args.type,
        label_override=args.label,
        note=args.note,
    )


def run_review_candidates_reject(args: argparse.Namespace) -> int:
    return reject_candidate(identifier=args.candidate, note=args.note)


def run_review_candidates_defer(args: argparse.Namespace) -> int:
    return defer_candidate(identifier=args.candidate, note=args.note)


def run_site_build_command(args: argparse.Namespace) -> int:
    _ = args
    options = SiteBuildOptions()
    return run_site_build(options)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
