"""Inline all demo dependencies into one local HTML file, retaining vendor notices."""

import argparse
import json
import re
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, nargs="?", default=Path("dist/BeltPick.html"))
    parser.add_argument(
        "--trial",
        type=Path,
        nargs="+",
        metavar="DIR",
        help="include one or more matching beltpick.cli output directories",
    )
    args = parser.parse_args()
    extra = ""
    if args.trial:
        from beltpick.replay import local_trials

        try:
            cases = local_trials(args.trial)
            payload = json.dumps(cases, allow_nan=False, separators=(",", ":"))
        except (ValueError, OSError, KeyError, TypeError, IndexError) as exc:
            parser.error(f"Cannot load trial: {exc}")
        extra = "\nLOGS.runs.push(..." + payload.replace("<", r"\u003c") + ");\n"
    folder = Path(__file__).resolve().parents[1]
    demo = folder / "demo"
    html = (demo / "index.html").read_text(encoding="utf-8")
    html = html.replace(
        '<link rel="stylesheet" href="style.css" />',
        "<style>\n" + (demo / "style.css").read_text(encoding="utf-8") + "\n</style>",
    )
    for source in re.findall('<script src="(.*?)"></script>', html):
        data = (demo / source).read_text(encoding="utf-8").replace("</script", r"<\/script")
        if source == "data/trials.js":
            data += extra
        html = html.replace(
            f'<script src="{source}"></script>', "<script>\n" + data + "\n</script>"
        )
    if "<script src=" in html or 'href="style.css"' in html or "<style>" not in html:
        raise RuntimeError("Demo still has external dependencies")
    notices = [
        folder / "THIRD_PARTY.md",
        demo / "vendor/three.LICENSE.txt",
        folder / "src/beltpick/assets/panda/LICENSE",
    ]
    notice = "\n".join(p.read_text(encoding="utf-8") for p in notices)
    html = html.replace("</body>", "<!--\n" + notice.replace("--", "—") + "\n-->\n</body>")
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(html, encoding="utf-8")
    print(args.output)


if __name__ == "__main__":
    main()
