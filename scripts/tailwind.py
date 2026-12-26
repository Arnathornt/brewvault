"""Build the stylesheet with Tailwind's standalone program (ADR 0020).

Usage: python scripts/tailwind.py [--watch]
"""

import hashlib
import platform
import subprocess
import sys
from pathlib import Path
from urllib.request import urlopen

VERSION = "4.3.5"
# From the digests of the GitHub release. Change them together with VERSION.
SHA256 = {
    "linux-x64": "e47695cee3f0d90623a91f3939b08bdee610eb5ad99340adff9d4145b284d6cc",
    "linux-arm64": "ffcd0d21dbd7c605dc12743ff0c0b47debc963c86b399674084c1c8f2c96ecad",
}
MACHINES = {"x86_64": "linux-x64", "aarch64": "linux-arm64"}

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "src/config/styles/app.css"
OUTPUT = ROOT / "src/config/static/app.css"


def program() -> Path:
    """The pinned program, downloaded the first time."""
    target = MACHINES.get(platform.machine()) if sys.platform == "linux" else None
    if target is None:
        raise SystemExit("No Tailwind program is pinned for this system. Use `make up`.")
    path = ROOT / ".tools" / f"tailwindcss-{VERSION}-{target}"
    if not path.exists():
        url = (
            "https://github.com/tailwindlabs/tailwindcss/releases/download/"
            f"v{VERSION}/tailwindcss-{target}"
        )
        with urlopen(url, timeout=120) as response:
            content = response.read()
        if hashlib.sha256(content).hexdigest() != SHA256[target]:
            raise SystemExit(f"The downloaded program does not match its SHA-256: {url}")
        path.parent.mkdir(exist_ok=True)
        partial = path.with_suffix(".part")
        partial.write_bytes(content)
        partial.chmod(0o755)
        partial.replace(path)
    return path


def main() -> None:
    mode = ["--watch"] if sys.argv[1:] == ["--watch"] else ["--minify"]
    command = [str(program()), "--input", str(SOURCE), "--output", str(OUTPUT), *mode]
    raise SystemExit(subprocess.run(command, check=False).returncode)


if __name__ == "__main__":
    main()
