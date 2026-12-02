"""Copy FreeLLMAPI's provider list into plugins/polytropos/freellmapi_providers.py.

check_updates.py runs it when FreeLLMAPI is bumped; by hand: vendor_freellmapi.py --tag v0.16.57 [--from <checkout>].
Only the block between the generated markers changes; Polytropos's own corrections stay as they are."""

import argparse
import json
import re
import sys
import urllib.request
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parent.parent
MODULE = ROOT / "plugins" / "polytropos" / "freellmapi_providers.py"
RAW = "https://raw.githubusercontent.com/tashfeenahmed/freellmapi/{tag}/{path}"
SOURCES = {"PLATFORMS": "client/src/components/keys/shared.tsx", "SEARCH_PROVIDERS": "client/src/lib/search.ts"}
START, END = "# --- generated: start", "# --- generated: end"
_ROW = re.compile(r"\{\s*value:\s*'([^'\\]+)',\s*label:\s*'((?:[^'\\]|\\.)*)',\s*url:\s*'((?:[^'\\]|\\.)*)'"
                  r"((?:\s*,\s*\w+:\s*(?:true|false))*)\s*,?\s*\}")
Fetch = Callable[[str], bytes]


def _unescape(text: str) -> str:
    return re.sub(r"\\(.)", r"\1", text)


def parse(source: str, name: str) -> list[tuple[str, str, str, bool, bool]]:
    """The rows of `export const <name> ... = [ ... ]` in a TypeScript file: (value, label, url, keyless, hidden)."""
    start = source.index(f"export const {name}")
    body = source[source.index("= [", start):source.index("\n]", start)]
    rows = [(m.group(1), _unescape(m.group(2)), _unescape(m.group(3)), bool(re.search(r"keyless:\s*true", m.group(4))),
             bool(re.search(r"hidden:\s*true", m.group(4)))) for m in _ROW.finditer(body)]
    if not rows or len(rows) != body.count("{ value:"):  # a new field or a new layout: stop rather than drop rows
        raise ValueError(f"FreeLLMAPI changed the layout of {name}; update scripts/vendor_freellmapi.py")
    return rows


def render(tag: str, tables: dict[str, list[tuple]]) -> str:
    lines = [f"{START} (scripts/vendor_freellmapi.py writes this block from FreeLLMAPI's sources)",
             f"TAG = {json.dumps(tag)}",
             "# (platform, FreeLLMAPI's label, signup URL, keyless, hidden)"]
    for name in SOURCES:
        lines.append(f"{name} = (")
        lines += [f"    ({', '.join(json.dumps(v, ensure_ascii=False) if isinstance(v, str) else str(v) for v in row)}),"
                  for row in tables[name]]
        lines.append(")")
    return "\n".join(lines + [END])


def write(module: Path, block: str) -> bool:
    """Put the block between the markers. Returns whether the file changed."""
    text = module.read_text(encoding="utf-8")
    head, rest = text.split(START, 1)
    tail = rest.split(END, 1)[1]
    new = head + block + tail
    if new == text:
        return False
    module.write_text(new, encoding="utf-8")
    return True


def vendor(tag: str, fetch: Fetch, module: Path = MODULE) -> bool:
    tables = {name: parse(fetch(RAW.format(tag=tag, path=path)).decode("utf-8"), name) for name, path in SOURCES.items()}
    return write(module, render(tag, tables))


def http_fetch(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "polytropos-check"}), timeout=30) as r:
        return r.read()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--from", dest="checkout", type=Path, help="read a local checkout of that tag instead")
    args = parser.parse_args(argv)
    fetch = http_fetch
    if args.checkout:
        fetch = lambda url: (args.checkout / url.split(f"/{args.tag}/", 1)[1]).read_bytes()  # noqa: E731
    changed = vendor(args.tag, fetch)
    print(f"{MODULE.name}: {'updated to' if changed else 'already at'} {args.tag}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
