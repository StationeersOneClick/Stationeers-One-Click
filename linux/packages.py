"""Get the official Windows client packages for Stationeers under Proton."""

from __future__ import annotations

import hashlib
import io
import json
import re
import stat
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


@dataclass(frozen=True)
class Package:
    path: Path
    version: str
    source: str
    sha256: str
    verified: bool
    pinned: bool = False


_BEP = "BepInEx/BepInEx"
_PAD = "StationeersLaunchPad/StationeersLaunchPad"
_ZIP_LIMIT = 64 * 1024 * 1024
_JSON_LIMIT = 16 * 1024 * 1024
_TESTED = {
    _BEP: ("v5.4.23.6", "BepInEx_win_x64_5.4.23.6.zip", 642076,
           "6c57a714a892efb4e9e1fef63d608a3391f30ec984031c465404e4ee381a0755"),
    _PAD: ("v1.3.0", "StationeersLaunchPad-client-v1.3.0.zip", 459918,
           "2b198f40fb5a3b31e51c56c08abc0167c9d1d05ad00098ab6f264d9623f9a61c"),
}


class _RateLimited(OSError):
    pass


def _tested(repo):
    tag, name, size, sha = _TESTED[repo]
    return tag, dict(name=name, size=size, digest="sha256:" + sha,
                     browser_download_url=f"https://github.com/{repo}/releases/download/{tag}/{name}")


class _GitHubRedirect(HTTPRedirectHandler):
    """Only release downloads may redirect to GitHub's signed storage URLs."""

    max_redirections = 4

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urlsplit(newurl)
        if (req.host == "api.github.com" or target.scheme != "https"
                or target.netloc not in {"github.com", "release-assets.githubusercontent.com",
                                         "objects.githubusercontent.com"}):
            raise ValueError("Unexpected GitHub redirect. Check your internet connection.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _get(url: str, limit: int, metadata: bool) -> bytes:
    request = Request(url, headers={
        "User-Agent": "Stationeers-One-Click-Linux",
        "Accept": "application/vnd.github+json" if metadata else "application/octet-stream",
    })
    try:
        with build_opener(_GitHubRedirect()).open(request, timeout=60) as response:
            if response.status != 200:
                raise OSError("Unexpected response from GitHub. Please retry.")
            body = response.read(limit + 1)
    except HTTPError as error:
        error.close()
        if error.code == 429 or (error.code == 403 and error.headers.get("X-RateLimit-Remaining") == "0"):
            raise _RateLimited("GitHub limited update checks. Please try again later.") from error
        raise OSError(f"GitHub returned HTTP {error.code}. Please retry.") from error
    if len(body) > limit:
        raise ValueError("GitHub response exceeded the expected size.")
    return body


def _latest(repo: str) -> tuple[str, dict]:
    # Select the newest compatible stable tag first. A changed package layout
    # must surface as an error, never a silent downgrade to an older release.
    for page in range(1, 21):
        url = f"https://api.github.com/repos/{repo}/releases?per_page=100&page={page}"
        releases = json.loads(_get(url, _JSON_LIMIT, metadata=True))
        if not isinstance(releases, list):
            raise ValueError(f"Invalid GitHub release list for {repo}.")
        for release in releases:
            if not isinstance(release, dict):
                raise ValueError(f"Invalid GitHub release for {repo}.")
            if release.get("draft") is not False or release.get("prerelease") is not False:
                continue
            tag = release.get("tag_name")
            if not isinstance(tag, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,100}", tag):
                raise ValueError(f"Unexpected GitHub release tag for {repo}.")
            version = tag[1:] if tag.startswith("v") else tag
            if repo == _BEP:
                if not version.startswith("5."):
                    continue
                name = f"BepInEx_win_x64_{version}.zip"
            else:
                name = f"StationeersLaunchPad-client-{tag}.zip"
            assets = release.get("assets")
            if not isinstance(assets, list):
                raise ValueError(f"Invalid GitHub assets for {repo} {tag}.")
            matches = [a for a in assets if isinstance(a, dict) and a.get("name") == name]
            if len(matches) != 1:
                raise ValueError(f"Expected exactly one {name} in the official release.")
            asset = matches[0]
            source = f"https://github.com/{repo}/releases/download/{tag}/{name}"
            if asset.get("browser_download_url") != source:
                raise ValueError(f"Unexpected download address for {name}.")
            if type(asset.get("size")) is not int or not 0 < asset["size"] <= _ZIP_LIMIT:
                raise ValueError(f"Unexpected file size for {name}.")
            return tag, asset
        if len(releases) < 100:
            break
    raise ValueError(f"No compatible stable release found for {repo}.")


def _download(repo, destination, status, release, pinned) -> Package:
    tag, asset = release
    path = destination / asset["name"]
    source = asset["browser_download_url"]
    status(f"Downloading {path.name}...")
    data = _get(source, asset["size"], metadata=False)
    if len(data) != asset["size"]:
        raise ValueError(f"Incomplete download of {path.name}. Please retry.")
    sha = hashlib.sha256(data).hexdigest()
    digest = asset.get("digest")
    if digest is not None and (not isinstance(digest, str) or digest.lower() != "sha256:" + sha):
        raise ValueError(f"GitHub checksum mismatch for {path.name}.")
    _validate_zip(data, plugin=repo == _PAD)
    # No unverified partial downloads, overwrites or writes through existing links.
    stream = path.open("xb")
    try:
        with stream:
            stream.write(data)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return Package(path, tag, source, sha, digest is not None, pinned)


def fetch(destination: Path, status: Callable[[str], None], fresh=False) -> tuple[Package, Package]:
    """Save BepInEx 5 x64 and the LaunchPad client in a fresh run directory."""
    if destination.is_symlink():
        raise ValueError("Cannot download through a linked folder.")
    destination.mkdir(parents=True, exist_ok=True)
    status("Checking official GitHub releases...")
    try:
        loader, client = _latest(_BEP), _latest(_PAD)
        pinned = False
    except _RateLimited:
        # A shared connection can exhaust anonymous API requests. Only a new
        # install can fall back to the exact tested pair, never an update.
        if not fresh:
            raise
        status("GitHub limited update checks. Using the tested releases with pinned SHA-256 hashes.")
        loader, client = _tested(_BEP), _tested(_PAD)
        pinned = True
    return (_download(_BEP, destination, status, loader, pinned),
            _download(_PAD, destination, status, client, pinned))


# Exact names avoid ambiguous Proton case folding, DOS device paths, traversal,
# alternate data streams and writes to unrelated files in the game directory.
_BEP_REQUIRED = {
    "winhttp.dll", "doorstop_config.ini",
    "BepInEx/core/BepInEx.dll", "BepInEx/core/BepInEx.Preloader.dll",
}
_CORE_LIBRARIES = (
    "0Harmony", "0Harmony20", "BepInEx", "BepInEx.Harmony", "BepInEx.Preloader",
    "HarmonyXInterop", "Mono.Cecil", "Mono.Cecil.Mdb", "Mono.Cecil.Pdb",
    "Mono.Cecil.Rocks", "MonoMod.RuntimeDetour", "MonoMod.Utils",
)
_BEP_FILES = {"winhttp.dll", "doorstop_config.ini", ".doorstop_version", "changelog.txt"} | {
    f"BepInEx/core/{name}.{ext}" for name in _CORE_LIBRARIES for ext in ("dll", "xml")
}
_PAD_REQUIRED = {"StationeersLaunchPad/StationeersLaunchPad.dll"}
_PAD_FILES = _PAD_REQUIRED | {
    "StationeersLaunchPad/LaunchPadBooster.dll",
    "StationeersLaunchPad/StationeersMods.Interface.dll",
    "StationeersLaunchPad/StationeersMods.Shared.dll",
}


def _validate_zip(data: bytes, plugin: bool) -> dict[str, bytes]:
    folders = {"StationeersLaunchPad/"} if plugin else {"BepInEx/", "BepInEx/core/"}
    allowed = _PAD_FILES if plugin else _BEP_FILES
    required = _PAD_REQUIRED if plugin else _BEP_REQUIRED
    prefix = "BepInEx/plugins/" if plugin else ""
    result = {}
    seen = set()
    total = 0
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if len(archive.infolist()) > 512:
                raise ValueError("Unexpected number of ZIP entries.")
            for entry in archive.infolist():
                name = entry.orig_filename  # ZipInfo.filename may truncate an embedded NUL.
                if name != entry.filename or name in seen or name not in allowed | folders:
                    raise ValueError(f"Unexpected or duplicate ZIP path {name!r}.")
                seen.add(name)
                directory = name in folders
                file_type = stat.S_IFMT(entry.external_attr >> 16)
                expected = stat.S_IFDIR if directory else stat.S_IFREG
                if (file_type not in (0, expected) or entry.external_attr & 0x400
                        or (not directory and entry.external_attr & 0x10)
                        or entry.flag_bits & 1
                        or entry.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
                    raise ValueError(f"Unsupported ZIP entry {name!r}.")
                if directory:
                    if entry.file_size:
                        raise ValueError("Unexpected contents in a ZIP directory.")
                    continue
                total += entry.file_size
                if total > _ZIP_LIMIT:
                    raise ValueError("Unpacked files exceed the size limit.")
                contents = archive.read(entry)
                if len(contents) != entry.file_size or (name in required and not contents):
                    raise ValueError(f"Incomplete file in ZIP at {name}.")
                if name.endswith(".dll") and not contents.startswith(b"MZ"):
                    raise ValueError(f"Invalid Windows DLL in ZIP at {name}.")
                result[prefix + name] = contents
    except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError) as error:
        raise ValueError("Invalid or corrupt ZIP. Please download a fresh copy.") from error
    missing = required - seen
    if missing:
        raise ValueError("The release is missing " + ", ".join(sorted(missing)) + ".")
    return result


def read_package(package: Package, plugin: bool) -> dict[str, bytes]:
    """Bind all validated game-relative paths and bytes to the original download."""
    if package.path.is_symlink() or not package.path.is_file():
        raise ValueError("Expected a regular downloaded ZIP file.")
    with package.path.open("rb") as stream:
        data = stream.read(_ZIP_LIMIT + 1)
    if len(data) > _ZIP_LIMIT or hashlib.sha256(data).hexdigest() != package.sha256.lower():
        raise ValueError("The downloaded ZIP changed. Restart setup for a fresh copy.")
    return _validate_zip(data, plugin)
