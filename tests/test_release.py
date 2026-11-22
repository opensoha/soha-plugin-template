import gzip
import hashlib
import io
import json
import shutil
import tarfile
import tempfile
import unittest
from pathlib import Path

from plugin_assets import MARKER, assets_path, publish_assets, release_stage
from plugin_release import (
    ATTESTATION,
    MANIFEST,
    SIGNATURE,
    asset_record,
    git,
    json_bytes,
    openssl,
    sign_release,
    verify_release,
)
from plugin_web_archive import validate_web_archive


TEMPLATE = Path(__file__).resolve().parents[1]
REPOSITORY = "https://github.com/example/diagnostics"


def write_archive(path, entries):
    with tarfile.open(path, "w:gz", format=tarfile.USTAR_FORMAT) as archive:
        for name, kind in entries:
            entry = tarfile.TarInfo(name)
            entry.type = kind
            if kind == tarfile.REGTYPE:
                entry.size = 5
                archive.addfile(entry, io.BytesIO(b"hello"))
            else:
                archive.addfile(entry)


class SignedReleaseTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        parent = Path(temporary.name).resolve()
        self.root = parent / "author"
        self.root.mkdir()
        shutil.copytree(TEMPLATE / "schemas", self.root / "schemas")
        (self.root / ".gitignore").write_text("/release/\n", encoding="utf-8")
        self.assets = self.root / "release"
        self.private = parent / "private.pem"
        self.public = parent / "trusted.pem"
        git(self.root, "init", "-q")
        openssl("genpkey", "-algorithm", "ED25519", "-out", self.private)
        self.public.write_bytes(openssl("pkey", "-in", self.private, "-pubout"))

        self.manifest = json.loads((TEMPLATE / MANIFEST).read_bytes())
        self.manifest["runtime"]["mode"] = "executable-package-v1"
        with release_stage(self.root, self.assets) as (stage, owned):
            artifact = stage / "web.tar.gz"
            write_archive(artifact, [("index.html", tarfile.REGTYPE)])
            self.manifest["components"] = {"web": asset_record(artifact)}
            publish_assets(self.root, self.assets, stage, [artifact.name], owned)

    def commit_manifest(self):
        path = self.root / MANIFEST
        path.write_bytes(json_bytes(self.manifest))
        git(self.root, "add", ".gitignore", MANIFEST, "schemas")
        git(self.root, "-c", "user.name=Template Tests", "-c", "user.email=tests@example.test",
            "-c", "commit.gpgsign=false", "commit", "-qm", "Fixture manifest")
        return git(self.root, "rev-parse", "HEAD").decode().strip()

    def sign(self, commit):
        sign_release(self.root, self.assets, REPOSITORY, commit, self.private)

    def verify(self, commit):
        verify_release(self.root, self.assets, REPOSITORY, commit, self.public)

    def sign_bytes_directly(self, commit, components):
        payload = self.assets / ATTESTATION
        manifest = (self.root / MANIFEST).read_bytes()
        payload.write_bytes(json_bytes({
            "schemaVersion": "1",
            "pluginId": self.manifest["id"],
            "version": self.manifest["version"],
            "repository": REPOSITORY,
            "commitSha": commit,
            "rawManifestSha256": hashlib.sha256(manifest).hexdigest(),
            "components": components,
        }))
        openssl("pkeyutl", "-sign", "-rawin", "-inkey", self.private,
                "-in", payload, "-out", self.assets / SIGNATURE)

    def test_valid_release_and_resigned_empty_inventory(self):
        commit = self.commit_manifest()
        self.sign(commit)
        self.verify(commit)
        self.sign_bytes_directly(commit, {})
        with self.assertRaisesRegex(ValueError, "does not match"):
            self.verify(commit)

    def test_illegal_manifest_cannot_be_signed_or_verified(self):
        self.manifest.pop("name")
        commit = self.commit_manifest()
        with self.assertRaisesRegex(ValueError, "Invalid plugin-manifest"):
            self.sign(commit)
        self.sign_bytes_directly(commit, self.manifest["components"])
        with self.assertRaisesRegex(ValueError, "Invalid plugin-manifest"):
            self.verify(commit)

        self.manifest["name"] = "Diagnostics"
        self.manifest["configSchema"] = {"x-soha-test-connection-action": "unknown.action"}
        commit = self.commit_manifest()
        with self.assertRaisesRegex(ValueError, "Invalid plugin-manifest"):
            self.sign(commit)

    def test_signed_nonarchive_bytes_are_rejected(self):
        artifact = self.assets / "web.tar.gz"
        artifact.write_bytes(b"This file is plain text.")
        self.manifest["components"]["web"] = asset_record(artifact)
        commit = self.commit_manifest()
        with self.assertRaisesRegex(ValueError, "Invalid Web archive"):
            self.sign(commit)
        self.sign_bytes_directly(commit, self.manifest["components"])
        with self.assertRaisesRegex(ValueError, "Invalid Web archive"):
            self.verify(commit)


class WebArchiveTest(unittest.TestCase):
    def test_index_paths_and_entry_types(self):
        file = tarfile.REGTYPE
        directory = tarfile.DIRTYPE
        link = tarfile.SYMTYPE
        entries = [("./", directory), ("./index.html", file), ("assets/script.js", file)]
        with tempfile.TemporaryDirectory() as temporary:
            archive = Path(temporary) / "web.tar.gz"
            write_archive(archive, entries)
            validate_web_archive(archive)
            for extra, reason in (
                (("index.html", file), "duplicate"),
                (("../escape.js", file), "invalid relative"),
                (("/absolute", file), "invalid relative"),
                (("dir\\bad", file), "invalid relative"),
                (("link", link), "only regular"),
                (("assets", file), "conflicts"),
            ):
                with self.subTest(extra=extra):
                    write_archive(archive, [*entries, extra])
                    with self.assertRaisesRegex(ValueError, reason):
                        validate_web_archive(archive)
            write_archive(archive, [("subdir/index.html", file)])
            with self.assertRaisesRegex(ValueError, "at its root"):
                validate_web_archive(archive)

    def test_duplicate_gnu_path_with_different_timestamps(self):
        def record(name, timestamp):
            entry = tarfile.TarInfo(name)
            header = bytearray(entry.tobuf(format=tarfile.GNU_FORMAT))
            header[345:357] = f"{timestamp:011o}\0".encode()
            header[148:156] = b" " * 8
            header[148:156] = f"{sum(header):06o}\0 ".encode()
            return header

        with tempfile.TemporaryDirectory() as temporary:
            archive = Path(temporary) / "gnu.tar.gz"
            index = record("index.html", 789)
            first = record("same.js", 123)
            second = record("same.js", 456)
            padding = bytes(2 * tarfile.BLOCKSIZE)
            archive.write_bytes(gzip.compress(index + first + padding))
            validate_web_archive(archive)
            archive.write_bytes(gzip.compress(index + first + second + padding))
            with self.assertRaisesRegex(ValueError, "duplicate"):
                validate_web_archive(archive)


class OutputOwnershipTest(unittest.TestCase):
    def test_managed_output_is_unchanged_on_collision_and_commit_failure(self):
        with tempfile.TemporaryDirectory() as temporary:
            parent = Path(temporary).resolve()
            root = parent / "author"
            root.mkdir()
            assets = root / "release"
            (root / "web" / "public").mkdir(parents=True)
            with self.assertRaisesRegex(ValueError, "outside the source"):
                assets_path(root, root / "web" / "public" / "out", writing=True)
            keep = assets / "backend-linux-amd64"
            unrelated = assets / "backend-linux-arm64"
            with release_stage(root, assets) as (stage, owned):
                (stage / keep.name).write_bytes(b"original")
                publish_assets(root, assets, stage, [keep.name], owned)
            original_marker = (assets / MARKER).read_bytes()
            unrelated.write_bytes(b"unrelated")

            with release_stage(root, assets) as (stage, owned):
                for file in (keep, unrelated):
                    (stage / file.name).write_bytes(b"rebuilt")
                with self.assertRaisesRegex(ValueError, "unmanaged release file"):
                    publish_assets(root, assets, stage, [keep.name, unrelated.name], owned)
            self.assertEqual(keep.read_bytes(), b"original")
            self.assertEqual(unrelated.read_bytes(), b"unrelated")

            def fail_manifest_update():
                raise OSError("manifest replacement failed")

            with release_stage(root, assets) as (stage, owned):
                (stage / keep.name).write_bytes(b"rebuilt")
                with self.assertRaisesRegex(OSError, "manifest replacement failed"):
                    publish_assets(root, assets, stage, [keep.name], owned, fail_manifest_update)
            self.assertEqual(keep.read_bytes(), b"original")
            self.assertEqual((assets / MARKER).read_bytes(), original_marker)

    def test_unmanaged_directory_and_directory_symlink_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            assets = root / "unmanaged"
            assets.mkdir()
            unrelated = assets / ATTESTATION
            unrelated.write_bytes(b"unrelated")
            with self.assertRaisesRegex(ValueError, "new, empty or template-managed"):
                with release_stage(root, assets):
                    self.fail("unmanaged directory was accepted")
            self.assertEqual(list(assets.iterdir()), [unrelated])
            symlink = root / "release"
            symlink.symlink_to(assets, target_is_directory=True)
            with self.assertRaisesRegex(ValueError, "cannot be a symlink"):
                assets_path(root, symlink, writing=True)


if __name__ == "__main__":
    unittest.main()
