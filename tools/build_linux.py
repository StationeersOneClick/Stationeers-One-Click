"""Build the two Linux downloads from an explicit list of project sources."""

import gzip
import hashlib
import io
from pathlib import Path
import tarfile
import zipfile


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "linux"
DIST = ROOT / "dist"
APP = "Stationeers-Setup-Linux.pyz"
ARCHIVE = "Stationeers-Setup-Linux.tar.gz"


def source(name):
    return (SOURCE / name).read_text(encoding="utf-8").encode("utf-8")


def build():
    DIST.mkdir(exist_ok=True)
    # Store scripts without compression to make the .pyz identical across zlib versions.
    buffer = io.BytesIO()
    buffer.write(b"#!/usr/bin/python3 -I\n")
    with zipfile.ZipFile(buffer, mode="w") as package:
        for name in ("__main__.py", "installer.py", "packages.py", "proton.py", "steam.py"):
            content = source(name)
            compile(content, name, "exec")
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            package.writestr(info, content)
    app = buffer.getvalue()
    (DIST / APP).write_bytes(app)
    (DIST / APP).chmod(0o755)
    with (DIST / ARCHIVE).open("wb") as stream:
        with gzip.GzipFile(filename="", fileobj=stream, mode="wb", mtime=0) as compressed:
            with tarfile.open(fileobj=compressed, mode="w", format=tarfile.USTAR_FORMAT) as archive:
                for name, data in (("Install.sh", source("Install.sh")), (APP, app),
                                   ("README.txt", source("README.txt"))):
                    entry = tarfile.TarInfo("Stationeers-One-Click/" + name)
                    entry.mode = 0o644 if name == "README.txt" else 0o755
                    entry.size = len(data)
                    archive.addfile(entry, io.BytesIO(data))
    for name in (APP, ARCHIVE):
        print(hashlib.sha256((DIST / name).read_bytes()).hexdigest(), " " + name)


if __name__ == "__main__":
    build()
