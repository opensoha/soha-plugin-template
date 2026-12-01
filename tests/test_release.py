import gzip
import hashlib
import io
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import plugin
from plugin_assets import MARKER, assets_path, publish_assets, release_stage
from plugin_release import (
    ATTESTATION,
    MANIFEST,
    SIGNATURE,
    SLOT_PROTOCOLS,
    SLOTS,
    asset_record,
    git,
    json_bytes,
    manifest_components,
    openssl,
    sign_release,
    validate_schema,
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


class TemplateVariantTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.parent = Path(temporary.name).resolve()

    def init(self, variant, name=None, slot=None):
        directory = self.parent / (name or variant.replace("+", "-"))
        command = [sys.executable, str(TEMPLATE / "plugin.py"), "init", str(directory),
                   "--variant", variant, "--id", "example.test-plugin",
                   "--name", "Example Plugin", "--publisher", "Example"]
        if slot:
            command.extend(["--slot", slot])
        subprocess.run(command, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return directory, json.loads((directory / MANIFEST).read_bytes())

    def test_all_six_canonical_variants_and_aliases(self):
        expected = {
            "manifest-only": {"backend": False, "web": False, "desktop": False, "bundleMode": None},
            "backend-only": {"backend": True, "web": False, "desktop": False, "bundleMode": None},
            "web-only": {"backend": False, "web": True, "desktop": False, "bundleMode": None},
            "fullstack": {"backend": True, "web": True, "desktop": False, "bundleMode": None},
            "app-dynamic": {"backend": False, "web": True, "desktop": True, "bundleMode": "dynamic"},
            "app-bundled": {"backend": False, "web": False, "desktop": True, "bundleMode": "packaged"},
        }
        aliases = {"manifest": "manifest-only", "go": "backend-only", "web": "web-only", "go+web": "fullstack"}
        for variant, fields in expected.items():
            with self.subTest(variant=variant):
                directory, manifest = self.init(variant)
                for component, present in fields.items():
                    if component == "bundleMode":
                        self.assertEqual(manifest.get("bundleMode"), present)
                    else:
                        self.assertEqual((directory / component).is_dir(), present)
                validate_schema(directory, "plugin-manifest", manifest)
                if variant == "manifest-only":
                    self.assertEqual(manifest["runtime"], {"mode": "manifest-only"})
                    self.assertEqual(manifest["capabilities"], {
                        "skills": ["example.test-plugin.skills"],
                        "mcpPresets": ["example.test-plugin.mcp"],
                        "dshHooks": ["example.test-plugin.activate"],
                    })
                    self.assertIn("extensionPoints", manifest)
                    self.assertNotIn("components", manifest)
                if variant in ("backend-only", "fullstack"):
                    self.assertEqual(manifest["capabilities"]["slots"], ["storage.driver"])
                    self.assertEqual(manifest["configSchema"]["x-soha-test-connection-action"],
                                     "storage.testConnection")
                if fields["desktop"]:
                    self.assertEqual(manifest["runtime"]["bundleMode"], fields["bundleMode"])
                    self.assertEqual(manifest["components"]["desktop"]["bundleMode"], fields["bundleMode"])
                    self.assertEqual(manifest["components"]["desktop"]["targets"],
                                     ["macos", "windows", "linux"])
                if variant in ("app-dynamic", "app-bundled"):
                    self.assertNotIn("capabilities", manifest)
                self.assertTrue((directory / "ci" / "github-actions-release.yml").is_file())
        for alias, canonical in aliases.items():
            with self.subTest(alias=alias):
                alias_dir, alias_manifest = self.init(alias)
                canonical_dir, canonical_manifest = self.init(canonical, f"{canonical}-canonical")
                self.assertEqual(alias_manifest["type"], canonical_manifest["type"])
                self.assertEqual(alias_manifest["runtime"], canonical_manifest["runtime"])
                self.assertEqual(alias_manifest.get("capabilities"), canonical_manifest.get("capabilities"))
                for component in ("backend", "web"):
                    self.assertEqual((alias_dir / component).is_dir(), (canonical_dir / component).is_dir())

    def test_every_slot_controls_manifest_and_verification_protocol(self):
        expected_protocols = {
            "storage.driver": "object-storage/v1",
            "ai.auth-provider": "ai.auth-provider/v1",
            "observe.signal-provider": "observe.signal-provider/v1",
            "identity.credential-broker": "identity.credential-broker/v1",
            "network.proxy-engine": "network.proxy-engine/v1",
        }
        self.assertEqual(dict(SLOT_PROTOCOLS), expected_protocols)
        for index, slot in enumerate(SLOTS):
            with self.subTest(slot=slot):
                directory, manifest = self.init("backend-only", f"slot-{index}", slot)
                self.assertEqual(manifest["capabilities"]["slots"], [slot])
                self.assertEqual(manifest["configSchema"]["x-soha-test-connection-action"],
                                 plugin.SLOT_ACTIONS[slot])
                stage = directory / "_stage"
                stage.mkdir()

                def fake_go_build(command, cwd=None, env=None, check=None):
                    Path(command[command.index("-o") + 1]).write_bytes(b"backend")

                with mock.patch.object(plugin.subprocess, "run", side_effect=fake_go_build):
                    backend = plugin.build_backend(manifest, ("linux/amd64",), stage, slot)
                self.assertEqual(set(backend), {"driverId", "protocol", "platforms"})
                self.assertEqual(backend["driverId"], manifest["id"])
                self.assertEqual(backend["protocol"], expected_protocols[slot])
                manifest["runtime"] = {"mode": plugin.EXECUTABLE_MODE}
                manifest["components"] = {"backend": backend}
                manifest_components(manifest)
                validate_schema(directory, "plugin-manifest", manifest)
        _, manifest = self.init("backend-only", "bad-slot")
        manifest["capabilities"]["slots"] = ["unknown.slot"]
        with self.assertRaisesRegex(ValueError, "Invalid plugin-manifest"):
            validate_schema(self.parent / "bad-slot", "plugin-manifest", manifest)

    def install_fake_sdk(self, directory):
        sdk = directory / "web" / "node_modules" / "@opensoha" / "plugin-ui-sdk"
        sdk.mkdir(parents=True)
        for name in ("index.js", "page.js", "protocol.js", "host.js", "LICENSE"):
            (sdk / name).write_text("export {};\n", encoding="utf-8")

    def build(self, directory):
        subprocess.run([sys.executable, "plugin.py", "build"], cwd=directory, check=True,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return json.loads((directory / MANIFEST).read_bytes())

    def test_dynamic_and_packaged_desktop_artifacts_build_offline(self):
        for variant, mode in (("app-dynamic", "dynamic"), ("app-bundled", "packaged")):
            with self.subTest(variant=variant):
                directory, _ = self.init(variant, variant)
                if variant == "app-dynamic":
                    self.install_fake_sdk(directory)
                manifest = self.build(directory)
                self.assertEqual(manifest["runtime"], {"mode": "executable-package-v1", "bundleMode": mode})
                desktop = manifest["components"]["desktop"]
                self.assertEqual(desktop["bundleMode"], mode)
                self.assertEqual(set(desktop["platforms"]), {"macos/arm64", "windows/amd64", "linux/amd64"})
                for artifact in desktop["platforms"].values():
                    self.assertTrue((directory / "release" / artifact["name"]).is_file())
                if variant == "app-dynamic":
                    self.assertIn("web", manifest["components"])
                    archive = directory / "release" / desktop["platforms"]["linux/amd64"]["name"]
                    with tarfile.open(archive, "r:gz") as bundle:
                        names = set(bundle.getnames())
                    self.assertIn("web/index.html", names)
                    self.assertIn("web/identity.js", names)
                    self.assertIn("web/sdk/index.js", names)

    def test_bundle_mode_mismatches_are_rejected(self):
        directory, manifest = self.init("app-bundled", "bundle-mismatch")
        manifest = self.build(directory)
        manifest["components"]["desktop"]["bundleMode"] = "dynamic"
        (directory / MANIFEST).write_bytes(json_bytes(manifest))
        with self.assertRaisesRegex(ValueError, "bundleMode"):
            manifest_components(manifest)


class RepositoryUrlAndDesktopSigningTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.parent = Path(temporary.name).resolve()
        self.directory = self.parent / "app"
        subprocess.run([
            sys.executable, str(TEMPLATE / "plugin.py"), "init", str(self.directory),
            "--variant", "app-bundled", "--id", "example.desktop", "--name", "Desktop",
            "--publisher", "Example",
        ], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        subprocess.run([sys.executable, "plugin.py", "build"], cwd=self.directory, check=True,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        git(self.directory, "init", "-q")
        git(self.directory, "add", ".")
        git(self.directory, "-c", "user.name=Template Tests", "-c", "user.email=tests@example.test",
            "-c", "commit.gpgsign=false", "commit", "-qm", "Desktop release")
        self.commit = git(self.directory, "rev-parse", "HEAD").decode().strip()
        self.assets = self.directory / "release"
        self.private = self.parent / "private.pem"
        self.public = self.parent / "trusted.pem"
        openssl("genpkey", "-algorithm", "ED25519", "-out", self.private)
        self.public.write_bytes(openssl("pkey", "-in", self.private, "-pubout"))

    def test_gitea_and_gitlab_https_repositories_sign_and_verify(self):
        for repository in ("https://git.example.com/org/plugin",
                           "https://gitlab.example.com/group/subgroup/plugin"):
            with self.subTest(repository=repository):
                sign_release(self.directory, self.assets, repository, self.commit, self.private)
                verify_release(self.directory, self.assets, repository, self.commit, self.public)

    def test_signature_repository_commit_and_artifact_tampering_fail(self):
        repository = "https://gitea.example.com/org/plugin"
        sign_release(self.directory, self.assets, repository, self.commit, self.private)
        with self.assertRaisesRegex(ValueError, "does not match"):
            verify_release(self.directory, self.assets, repository + "-other", self.commit, self.public)
        signature = self.assets / SIGNATURE
        original_signature = signature.read_bytes()
        signature.write_bytes(bytes([original_signature[0] ^ 1]) + original_signature[1:])
        with self.assertRaises(subprocess.CalledProcessError):
            verify_release(self.directory, self.assets, repository, self.commit, self.public)
        signature.write_bytes(original_signature)
        manifest = json.loads((self.directory / MANIFEST).read_bytes())
        artifact = self.assets / manifest["components"]["desktop"]["platforms"]["linux/amd64"]["name"]
        artifact.write_bytes(artifact.read_bytes() + b"tampered")
        with self.assertRaisesRegex(ValueError, "Size or SHA-256 mismatch"):
            verify_release(self.directory, self.assets, repository, self.commit, self.public)

    def test_non_https_and_unsafe_repository_urls_are_rejected(self):
        for repository in ("http://gitea.example.com/org/plugin",
                           "https://gitea.example.com/org/plugin.git",
                           "https://gitea.example.com/org/../plugin"):
            with self.subTest(repository=repository):
                with self.assertRaises(ValueError):
                    sign_release(self.directory, self.assets, repository, self.commit, self.private)


if __name__ == "__main__":
    unittest.main()
