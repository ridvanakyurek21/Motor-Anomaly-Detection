"""Re-download only the pinned small subset; verifies bytes and SHA256 before rename."""

import json
from pathlib import Path
import urllib.request

from .schema import sha256


def main():
    root = Path(__file__).resolve().parent / "datasets/openbldc"
    manifest = json.loads((root / "download_manifest.json").read_text())
    for item in manifest["files"]:
        path = (root / item["path"]).resolve()
        if not path.is_relative_to(root.resolve()):
            raise ValueError("Unsafe path")
        if path.exists() and sha256(path) == item["sha256"]:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".partial")
        try:
            with urllib.request.urlopen(item["url"], timeout=30) as response, temp.open("wb") as out:
                size = 0
                while block := response.read(1024*1024):
                    size += len(block)
                    if size > item["bytes"]:
                        raise ValueError("Download exceeds pinned size")
                    out.write(block)
            if size != item["bytes"] or sha256(temp) != item["sha256"]:
                raise ValueError("Download checksum mismatch")
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
