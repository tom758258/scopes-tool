"""Command dispatch for Scopes release builders, acceptance and handoff."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

from release_acceptance import acceptance, stage, verify_accepted
from release_artifacts import verify_assets
from release_builders import (
    CommandError,
    build_bundle,
    build_desktop,
    build_release,
    require,
)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("bundle", help="Build the shared Windows onedir bundle")
    commands.add_parser("desktop", help="Build the Electron Desktop directory")

    release = commands.add_parser("release", help="Build ordinary release artifacts")
    release.add_argument("--release-root", default="release", type=Path)

    formal = commands.add_parser("acceptance", help="Run formal release acceptance")
    formal.add_argument(
        "--output-root", default=".tmp_tests/release_acceptance", type=Path
    )

    stage_parser = commands.add_parser(
        "stage", help="Stage the single passed acceptance run for upload"
    )
    stage_parser.add_argument("--output-root", required=True, type=Path)
    stage_parser.add_argument("--destination", required=True, type=Path)
    stage_parser.add_argument("--version", required=True)
    stage_parser.add_argument("--commit", required=True)

    verify = commands.add_parser(
        "verify-assets", help="Verify release artifacts and optional acceptance report"
    )
    verify.add_argument("--directory", required=True, type=Path)
    verify.add_argument("--version", required=True)
    verify.add_argument("--report", type=Path)
    verify.add_argument("--commit")

    args = parser.parse_args(argv)
    if args.command == "bundle":
        build_bundle()
    elif args.command == "desktop":
        build_desktop()
    elif args.command == "release":
        build_release(args.release_root)
    elif args.command == "acceptance":
        acceptance(args.output_root)
    elif args.command == "stage":
        stage(args.output_root, args.destination, args.version, args.commit)
    elif args.report:
        require(args.commit, "A report requires an expected commit")
        verify_accepted(args.directory, args.report, args.version, args.commit)
    else:
        require(not args.commit, "A commit requires an acceptance report")
        verify_assets(args.directory, args.version)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except CommandError as exc:
        print(f"Release tooling failed: {exc}", file=sys.stderr)
        raise SystemExit(exc.exit_code)
    except Exception as exc:
        print(f"Release tooling failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
