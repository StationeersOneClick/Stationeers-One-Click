"""Offline tests for the Proton client's downloader and ZIP validation."""

import hashlib
import io
import json
import stat
import sys
import tempfile
import unittest
import warnings
import zipfile
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "linux"))
from packages import Package, _GitHubRedirect, fetch, read_package
import packages


CORE = "BepInEx/core/BepInEx.dll"
CLIENT = "StationeersLaunchPad/StationeersLaunchPad.dll"
LOADER = {
    "winhttp.dll": b"MZwinhttp",
    "doorstop_config.ini": b"enabled=true",
    CORE: b"MZcore",
    "BepInEx/core/BepInEx.Preloader.dll": b"MZpreloader",
}
PLUGIN = {
    CLIENT: b"MZclient",
    "StationeersLaunchPad/StationeersMods.Shared.dll": b"MZshared",
}


def make_zip(files):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, contents in files:
            archive.writestr(path, contents)
    return data.getvalue()


def release(repo, tag, name, payload):
    return {
        "draft": False,
        "prerelease": False,
        "tag_name": tag,
        "assets": [{
            "name": name,
            "size": len(payload),
            "browser_download_url": f"https://github.com/{repo}/releases/download/{tag}/{name}",
            "digest": "sha256:" + hashlib.sha256(payload).hexdigest(),
        }],
    }


class DownloadTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.dest = Path(directory.name)
        loader = make_zip(LOADER.items())
        plugin = make_zip(PLUGIN.items())
        self.bep = release("BepInEx/BepInEx", "v5.4", "BepInEx_win_x64_5.4.zip", loader)
        self.pad = release("StationeersLaunchPad/StationeersLaunchPad", "v1.3",
                           "StationeersLaunchPad-client-v1.3.zip", plugin)
        self.asset = self.bep["assets"][0]
        self.pages = {
            "https://api.github.com/repos/BepInEx/BepInEx/releases?per_page=100&page=1": [
                dict(self.bep, draft=True, assets=[]), dict(self.bep, prerelease=True, assets=[]),
                dict(self.bep, tag_name="v6.0", assets=[]), self.bep,
            ],
            "https://api.github.com/repos/StationeersLaunchPad/StationeersLaunchPad/releases"
            "?per_page=100&page=1": [self.pad],
        }
        self.assets = {
            self.asset["browser_download_url"]: loader,
            self.pad["assets"][0]["browser_download_url"]: plugin,
        }
        self.log = []
        opener = patch("packages.build_opener")
        opener.start().return_value.open.side_effect = self.respond
        self.addCleanup(opener.stop)

    def respond(self, request, timeout):
        self.assertGreater(timeout, 0)
        url = request.full_url
        response = io.BytesIO(json.dumps(self.pages[url]).encode() if url in self.pages else self.assets[url])
        response.status = 200
        return response

    def test_downloads_stable_proton_and_client(self):
        self.pad["assets"].append({"name": "StationeersLaunchPad-server-v1.3.zip"})
        self.bep["assets"].append({"name": "BepInEx_linux_x64_5.4.zip"})
        bep, pad = fetch(self.dest, self.log.append)
        self.assertEqual((bep.version, pad.version), ("v5.4", "v1.3"))
        self.assertTrue(bep.verified and pad.verified)
        self.assertEqual(read_package(bep, False), LOADER)
        self.assertEqual(read_package(pad, True), {"BepInEx/plugins/" + k: v for k, v in PLUGIN.items()})
        for package in (bep, pad):
            self.assertEqual(package.path.read_bytes(), self.assets[package.source])
            self.assertIn(package.path.name, " ".join(self.log))

    def test_no_published_digest_is_reported(self):
        del self.asset["digest"]
        bep, _ = fetch(self.dest, self.log.append)
        self.assertFalse(bep.verified)
        self.assertEqual(read_package(bep, False), LOADER)

    def test_rate_limit_only_allows_verified_fresh_install(self):
        def limited(request, timeout):
            if request.host == "api.github.com":
                raise HTTPError(request.full_url, 403, "Rate limit", {"X-RateLimit-Remaining": "0"}, None)
            return self.respond(request, timeout)

        with patch("packages.build_opener") as opener:
            opener.return_value.open.side_effect = limited
            with self.assertRaisesRegex(OSError, "limited"):
                fetch(self.dest, self.log.append)
            self.assertFalse(list(self.dest.iterdir()))
            tested = {repo: (release["tag_name"], asset["name"], asset["size"], asset["digest"][7:])
                      for repo, release in ((packages._BEP, self.bep), (packages._PAD, self.pad))
                      for asset in release["assets"]}
            with patch.dict(packages._TESTED, tested):
                pair = fetch(self.dest, self.log.append, fresh=True)
                self.assertTrue(all(p.verified and p.pinned for p in pair))
                self.assertTrue(any("tested releases" in m for m in self.log))
                with patch.dict(packages._TESTED, {packages._BEP: (*tested[packages._BEP][:3], "0" * 64)}):
                    with self.assertRaisesRegex(ValueError, "checksum"):
                        fetch(self.dest / "corrupt", self.log.append, fresh=True)

    def test_invalid_metadata_and_replies_never_saved(self):
        for key, value in [
            ("name", "../escape.zip"), ("name", "BepInEx_win_x86_5.4.zip"),
            ("browser_download_url", "https://github.com/other/file.zip"),
            ("browser_download_url", self.asset["browser_download_url"].replace("https", "http")),
            ("size", 0), ("size", self.asset["size"] - 1), ("size", self.asset["size"] + 1),
            ("size", 2 ** 30), ("digest", "sha256:" + "0" * 64),
        ]:
            with self.subTest(key=key, value=value), patch.dict(self.asset, {key: value}):
                with self.assertRaises(ValueError):
                    fetch(self.dest, self.log.append)
                self.assertFalse(list(self.dest.iterdir()))

    def test_ambiguous_latest_does_not_downgrade(self):
        pages = next(iter(self.pages.values()))
        pages.insert(-1, dict(self.bep, assets=[self.asset, self.asset]))
        with self.assertRaisesRegex(ValueError, "exactly one"):
            fetch(self.dest, self.log.append)

    def test_existing_file_is_never_overwritten(self):
        target = self.dest / self.asset["name"]
        target.write_bytes(b"keep")
        with self.assertRaises(FileExistsError):
            fetch(self.dest, self.log.append)
        self.assertEqual(target.read_bytes(), b"keep")

    def test_redirect_policy(self):
        handler = _GitHubRedirect()
        source = Request(self.asset["browser_download_url"])
        safe = "https://release-assets.githubusercontent.com/download?signature=example"
        self.assertEqual(handler.redirect_request(source, None, 302, "", {}, safe).full_url, safe)
        for url in ("http://github.com/path", "https://github.com.example/path", "https://github.com@evil.com/"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                handler.redirect_request(source, None, 302, "", {}, url)
        with self.assertRaises(ValueError):
            handler.redirect_request(Request(next(iter(self.pages))), None, 302, "", {}, safe)


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.file = Path(directory.name) / "fixture.zip"

    def package(self, payload):
        self.file.write_bytes(payload)
        return Package(self.file, "fixture", "fixture", hashlib.sha256(payload).hexdigest(), True)

    def test_rejects_unsafe_paths_and_extraneous_files(self):
        for name in ("../other.dll", "/other.dll", "C:/other.dll", r"BepInEx\core\other.dll",
                     "BepInEx/core/./BepInEx.dll", "BepInEx/core/NUL.dll", "BepInEx/core/Test.dll",
                     "BepInEx/core/other.dll:stream", "BepInEx/core/evil.sh", "rocketstation.exe",
                     "BepInEx/core/bepinex.dll", "other/", "StationeersLaunchPad/extra.dll"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                read_package(self.package(make_zip([*LOADER.items(), (name, b"MZextra")])), False)

    def test_rejects_wrong_plugin_layout(self):
        for name in ("StationeersLaunchPad.dll", "BepInEx/plugins/" + CLIENT, "other/" + CLIENT):
            with self.subTest(name=name), self.assertRaises(ValueError):
                read_package(self.package(make_zip([(name, b"MZplugin")])), True)

    def test_rejects_duplicate_and_symlink_entries(self):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            payload = make_zip([*PLUGIN.items(), (CLIENT, b"MZduplicate")])
        with self.assertRaises(ValueError):
            read_package(self.package(payload), True)
        for attr in (stat.S_IFLNK << 16, stat.S_IFCHR << 16, 0x400):
            entry = zipfile.ZipInfo(CLIENT)
            entry.external_attr = attr
            with self.subTest(attr=attr), self.assertRaises(ValueError):
                read_package(self.package(make_zip([(entry, b"MZlink")])), True)

    def test_rejects_missing_empty_and_invalid_required_files(self):
        for name in LOADER:
            damaged = LOADER.copy()
            del damaged[name]
            with self.subTest(name=name), self.assertRaises(ValueError):
                read_package(self.package(make_zip(damaged.items())), False)
        for body in (b"", b"not a DLL"):
            with self.subTest(body=body), self.assertRaises(ValueError):
                read_package(self.package(make_zip([(CLIENT, body)])), True)

    def test_rejects_tampered_corrupt_and_oversized_archives(self):
        pkg = self.package(make_zip(PLUGIN.items()))
        self.file.write_bytes(b"altered")
        with self.assertRaisesRegex(ValueError, "changed"):
            read_package(pkg, True)
        with self.assertRaises(ValueError):
            read_package(self.package(b"invalid archive"), True)
        pkg = self.package(make_zip([(CLIENT, b"MZ" + b"x" * 8192)]))
        with patch("packages._ZIP_LIMIT", 4096), self.assertRaisesRegex(ValueError, "Unpacked"):
            read_package(pkg, True)


if __name__ == "__main__":
    unittest.main()
