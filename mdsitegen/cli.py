"""Command-line interface: ``build``, ``init`` and ``serve``.

Run as ``python3 -m mdsitegen <command>`` or via the ``mdsitegen``
console script declared in pyproject.toml.
"""

from __future__ import annotations

import argparse
import functools
import http.server
import sys
from pathlib import Path

from .builder import build, init_site

__all__ = ["main", "make_server", "build_parser"]


def make_server(out: str | Path, host: str = "127.0.0.1",
                port: int = 8000) -> http.server.ThreadingHTTPServer:
    """Create (but do not start) an HTTP server for the output dir.

    Separated from the ``serve`` command so tests can bind port 0,
    run ``serve_forever`` in a thread and shut it down cleanly.
    """
    out = Path(out)
    handler = functools.partial(
        http.server.SimpleHTTPRequestHandler, directory=str(out)
    )
    return http.server.ThreadingHTTPServer((host, port), handler)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mdsitegen",
        description="Static site generator from Markdown (stdlib only).",
    )
    sub = parser.add_subparsers(dest="command")

    p_build = sub.add_parser("build", help="build the site")
    p_build.add_argument("--src", default=".",
                         help="source directory (default: current directory)")
    p_build.add_argument("--out", default="_site",
                         help="output directory (default: _site)")
    p_build.add_argument("--config", default=None,
                         help="path to site.json (default: <src>/site.json)")

    p_init = sub.add_parser("init", help="scaffold a new site")
    p_init.add_argument("path", nargs="?", default=".",
                        help="directory to create the site in (default: .)")

    p_serve = sub.add_parser("serve", help="serve the built site over HTTP")
    p_serve.add_argument("--out", default="_site",
                         help="output directory to serve (default: _site)")
    p_serve.add_argument("--host", default="127.0.0.1",
                         help="host/interface to bind (default: 127.0.0.1)")
    p_serve.add_argument("--port", type=int, default=8000,
                         help="port to listen on (default: 8000)")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "build":
        stats = build(args.src, args.out, config_path=args.config)
        print(
            f"Built {stats['total']} post(s): {stats['rendered']} rendered, "
            f"{stats['skipped']} skipped (up to date), "
            f"{stats['drafts']} draft(s) excluded -> {stats['output_dir']}"
        )
        return 0

    if args.command == "init":
        dest = init_site(args.path)
        print(f"Created new site in {dest}")
        print("Next: python3 -m mdsitegen build --src "
              f"{dest} --out {dest}/_site")
        return 0

    if args.command == "serve":
        out = Path(args.out)
        if not out.is_dir():
            print(f"error: output directory not found: {out} "
                  "(run 'build' first)", file=sys.stderr)
            return 1
        server = make_server(out, host=args.host, port=args.port)
        host, port = server.server_address[:2]
        print(f"Serving {out} at http://{host}:{port}/ (Ctrl+C to stop)")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nStopped.")
        finally:
            server.server_close()
        return 0

    parser.print_help()
    return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
