#!/usr/bin/env python3
"""Scaffold and publish a Soha plugin from its root manifest."""

import argparse
import gzip
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path, PurePosixPath

from plugin_assets import assets_path, publish_assets, release_stage
from plugin_release import (
    BUNDLE_MODES,
    DESKTOP_TARGETS,
    DRIVER_ID,
    EXECUTABLE_MODE,
    MANIFEST,
    PLATFORM,
    SLOT_PROTOCOLS,
    SLOTS,
    asset_record,
    json_bytes,
    manifest_components,
    matches,
    read_manifest,
    require,
    sign_release,
    validate_identity,
    validate_schema,
    verify_release,
)
from plugin_web_archive import validate_web_archive


ROOT = Path(__file__).resolve().parent
SDK_WEB_FILES = ("index.js", "page.js", "protocol.js", "host.js")
VARIANTS = {
    "manifest-only": (),
    "backend-only": ("backend",),
    "web-only": ("web",),
    "fullstack": ("backend", "web"),
    "app-dynamic": ("web", "desktop"),
    "app-bundled": ("desktop",),
    "manifest": (),
    "go": ("backend",),
    "web": ("web",),
    "go+web": ("backend", "web"),
}
LEGACY_VARIANTS = {
    "manifest": "manifest-only",
    "go": "backend-only",
    "web": "web-only",
    "go+web": "fullstack",
}
DEFAULT_SLOTS = {
    "manifest-only": None,
    "backend-only": "storage.driver",
    "web-only": None,
    "fullstack": "storage.driver",
    "app-dynamic": None,
    "app-bundled": None,
}
SLOT_ACTIONS = {
    "storage.driver": "storage.testConnection",
    "ai.auth-provider": "ai.testConnection",
    "observe.signal-provider": "observe.testConnection",
    "identity.credential-broker": "identity.testConnection",
    "network.proxy-engine": "network.testConnection",
}
SLOT_TYPES = {
    "storage.driver": "resource-extension",
    "ai.auth-provider": "ai-provider-adapter",
    "observe.signal-provider": "observability-provider",
    "identity.credential-broker": "identity-template",
    "network.proxy-engine": "gateway-policy-pack",
}
DESKTOP_SOURCES = {
    "app-dynamic": "desktop-dynamic",
    "app-bundled": "desktop-bundled",
}
DEFAULT_DESKTOP_PLATFORMS = ("macos/arm64", "windows/amd64", "linux/amd64")
DEFAULT_PLATFORMS = ("linux/amd64", "linux/arm64")
SEMVER = r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"


def canonical_variant(value):
    return LEGACY_VARIANTS.get(value, value)


def init_project(args):
    validate_identity(args.id, args.version)
    require(matches(SEMVER, args.version), "Use a Semantic Version such as 0.1.0")
    prerelease = args.version.split("+", 1)[0].partition("-")[2]
    require(all(not (part.isdigit() and len(part) > 1 and part.startswith("0"))
                for part in prerelease.split(".")), "Numeric pre-release identifiers cannot have leading zeros")
    require(args.name.strip() and args.publisher.strip(), "Specify a name and publisher")
    variant = canonical_variant(args.variant)
    directories = VARIANTS[variant]
    backend = "backend" in directories
    slot = args.slot or DEFAULT_SLOTS[variant]
    if slot is not None:
        require(slot in SLOTS, f"Unsupported capability slot: {slot}")
        require(backend, "--slot requires a backend-only or fullstack variant")
    if backend:
        require(matches(DRIVER_ID, args.id),
                "For this Go starter, use a plugin ID that also qualifies as a driver ID")
    require((ROOT / "starter").is_dir(), "Run init from the template repository")

    _, manifest = read_manifest(ROOT)
    manifest.update(id=args.id, name=args.name, publisher=args.publisher, version=args.version)
    if directories:
        for field in ("extensionPoints", "skills", "mcpPresets", "dshHooks", "extensions", "capabilities"):
            manifest.pop(field, None)
        manifest["type"] = SLOT_TYPES[slot] if backend and slot else "ui-extension"
        manifest["description"] = "Describe the extensions this executable plugin provides."
        if backend and slot is not None:
            manifest["capabilities"] = {"slots": [slot]}
    if backend:
        manifest["configSchema"] = {
            "type": "object",
            "description": "The read-only sample denies connection tests that require read and write access.",
            "x-soha-test-connection-action": SLOT_ACTIONS[slot or "storage.driver"],
        }
    if variant in ("app-dynamic", "app-bundled"):
        bundle_mode = "dynamic" if variant == "app-dynamic" else "packaged"
        manifest["bundleMode"] = bundle_mode
        manifest["runtime"] = {"mode": EXECUTABLE_MODE, "bundleMode": bundle_mode}
        manifest["components"] = {"desktop": {
            "bundleMode": bundle_mode, "targets": list(DESKTOP_TARGETS),
        }}
    if not directories:
        manifest["runtime"] = {"mode": "manifest-only"}
        manifest["capabilities"] = {
            "skills": [f"{args.id}.skills"],
            "mcpPresets": [f"{args.id}.mcp"],
            "dshHooks": [f"{args.id}.activate"],
        }
        manifest["extensionPoints"] = {
            "ai": {
                "skillPacks": [{"id": f"{args.id}.skills", "label": args.name}],
                "mcpPresets": [{"id": f"{args.id}.mcp", "label": args.name}],
            }
        }

    destination = args.directory.resolve()
    require(not destination.is_relative_to((ROOT / "starter").resolve()),
            "Create the author directory outside the starter source tree")
    destination.mkdir()
    for file in ("plugin.py", "plugin_assets.py", "plugin_release.py", "plugin_web_archive.py",
                 "requirements.txt", "README.md", "README-cn.md", ".gitignore", "LICENSE"):
        shutil.copyfile(ROOT / file, destination / file)
    shutil.copytree(ROOT / "schemas", destination / "schemas")
    for directory in directories:
        # Copy only starter source. Locally installed tools and dependencies stay outside the scaffold.
        source = ROOT / "starter" / DESKTOP_SOURCES.get(variant, directory) if directory == "desktop" \
            else ROOT / "starter" / directory
        shutil.copytree(source, destination / directory,
                        ignore=shutil.ignore_patterns("node_modules", "dist", ".DS_Store"))
    if "desktop" in directories:
        descriptor_name = "soha-bundle.json" if variant == "app-dynamic" else "soha-app-bundle.json"
        descriptor_path = destination / "desktop" / descriptor_name
        descriptor = json.loads(descriptor_path.read_bytes())
        descriptor.update(pluginId=args.id, version=args.version)
        descriptor_path.write_bytes(json_bytes(descriptor))
    shutil.copytree(ROOT / "starter" / "ci", destination / "ci")
    if not directories:
        for file in ("package.json", "package-lock.json", "validate-manifest.mjs"):
            shutil.copyfile(ROOT / file, destination / file)
        shutil.copytree(ROOT / ".github", destination / ".github")
    (destination / MANIFEST).write_bytes(json_bytes(manifest))
    print(f"Created {variant} plugin at {destination}")


def build_backend(manifest, platforms, stage, slot):
    require(matches(DRIVER_ID, manifest["id"]), "Use a plugin ID that also qualifies as a driver ID")
    require(slot in SLOT_PROTOCOLS, f"Unsupported backend slot: {slot}")
    result = {}
    for platform in platforms:
        require(matches(PLATFORM, platform), f"Use GOOS/GOARCH for a platform, got {platform!r}")
        goos, goarch = platform.split("/")
        name = f"backend-{goos}-{goarch}" + (".exe" if goos == "windows" else "")
        binary = stage / name
        env = dict(os.environ, GOWORK="off", CGO_ENABLED="0", GOOS=goos, GOARCH=goarch)
        identity = f"-X main.pluginID={manifest['id']} -X main.version={manifest['version']}"
        subprocess.run(["go", "build", "-mod=readonly", "-trimpath", "-buildvcs=false",
                        "-ldflags", identity, "-o", binary, "."],
                       cwd=ROOT / "backend", env=env, check=True)
        result[platform] = asset_record(binary)
    return {"driverId": manifest["id"], "protocol": SLOT_PROTOCOLS[slot], "platforms": result}


def copy_static_files(source, destination):
    require(source.is_dir() and not source.is_symlink(), "Expected a regular web/public directory")
    for path in sorted(source.iterdir()):
        require(not path.is_symlink(), f"Web assets cannot contain symlinks: {path.name}")
        require("\\" not in path.name, f"Web assets require POSIX paths: {path.name}")
        output = destination / path.name
        if path.is_dir():
            output.mkdir()
            copy_static_files(path, output)
        else:
            require(path.is_file(), f"Web assets must be regular files: {path.name}")
            shutil.copyfile(path, output)


def prepare_web(manifest, public):
    web = ROOT / "web"
    public.mkdir()
    copy_static_files(web / "public", public)
    require((public / "index.html").is_file(), "The web bundle requires web/public/index.html")
    sdk = web / "node_modules" / "@opensoha" / "plugin-ui-sdk"
    sdk_dist = next((path for path in (sdk / "dist", sdk)
                     if all((path / file).is_file() for file in SDK_WEB_FILES)), None)
    require(sdk_dist is not None, "Install the published SDK in web/ before building")
    (public / "sdk").mkdir()
    for file in SDK_WEB_FILES:
        shutil.copyfile(sdk_dist / file, public / "sdk" / file)
    shutil.copyfile(sdk / "LICENSE", public / "sdk" / "LICENSE")

    identity = {"pluginId": manifest["id"], "version": manifest["version"]}
    identity_file = public / "identity.js"
    with identity_file.open("xb") as output:
        output.write(b"export const identity = " + json_bytes(identity))


def build_web(manifest, stage):
    public = stage / "site"
    prepare_web(manifest, public)

    bundle = stage / "web.tar.gz"
    with bundle.open("wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as compressed:
        with tarfile.open(fileobj=compressed, mode="w", format=tarfile.USTAR_FORMAT) as archive:
            for file in sorted(public.rglob("*")):
                path = PurePosixPath(file.relative_to(public)).as_posix()
                if not file.is_file():
                    continue
                entry = tarfile.TarInfo(path)
                entry.mode = 0o644
                entry.size = file.stat().st_size
                with file.open("rb") as stream:
                    archive.addfile(entry, stream)
    validate_web_archive(bundle)
    return asset_record(bundle)


def selected_slot(manifest):
    slots = (manifest.get("capabilities") or {}).get("slots", [])
    require(len(slots) <= 1, "This starter builds one backend capability slot at a time")
    return slots[0] if slots else "storage.driver"


def desktop_bundle_mode(manifest):
    runtime = manifest.get("runtime") or {}
    desktop = (manifest.get("components") or {}).get("desktop") or {}
    values = [value for value in (manifest.get("bundleMode"), runtime.get("bundleMode"),
                                  desktop.get("bundleMode")) if value is not None]
    require(values, "Desktop plugins must declare bundleMode dynamic or packaged")
    require(len(set(values)) == 1 and values[0] in BUNDLE_MODES,
            "Manifest, runtime and desktop bundleMode values must agree")
    return values[0]


def copy_bundle_tree(source, destination):
    require(source.is_dir() and not source.is_symlink(), f"Expected a regular {source.name} directory")
    destination.mkdir(parents=True, exist_ok=True)
    for path in sorted(source.iterdir()):
        require(not path.is_symlink(), f"Desktop assets cannot contain symlinks: {path.name}")
        output = destination / path.name
        if path.is_dir():
            copy_bundle_tree(path, output)
        else:
            require(path.is_file(), f"Desktop assets must be regular files: {path.name}")
            shutil.copyfile(path, output)


def desktop_target(platform):
    require(matches(PLATFORM, platform), f"Use GOOS/GOARCH for a desktop platform, got {platform!r}")
    target = "macos" if platform.startswith("darwin/") else platform.split("/", 1)[0]
    require(target in DESKTOP_TARGETS, f"Unsupported desktop target: {target}")
    return target


def build_desktop(manifest, stage, platforms, bundle_mode, targets, web_source=None):
    require((ROOT / "desktop").is_dir(), "Install the desktop starter before building it")
    require(bundle_mode in BUNDLE_MODES, "Desktop bundleMode must be dynamic or packaged")
    require(isinstance(targets, list) and targets and all(target in DESKTOP_TARGETS for target in targets),
            "Desktop targets must use macos, windows or linux")
    result = {}
    for platform in platforms:
        target = desktop_target(platform)
        require(target in targets, f"Desktop platform is outside its declared targets: {platform}")
        with tempfile.TemporaryDirectory(dir=stage, prefix=".desktop-") as temporary:
            payload = Path(temporary)
            descriptor = {
                "pluginId": manifest["id"],
                "version": manifest["version"],
                "bundleMode": bundle_mode,
                "target": target,
                "platform": platform,
                "targets": targets,
            }
            (payload / "bundle.json").write_bytes(json_bytes(descriptor))
            copy_bundle_tree(ROOT / "desktop", payload / "plugin")
            if web_source is not None:
                copy_bundle_tree(web_source, payload / "web")
            name = f"desktop-{platform.replace('/', '-')}.tar.gz"
            bundle = stage / name
            with bundle.open("wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw,
                                                         mtime=0) as compressed:
                with tarfile.open(fileobj=compressed, mode="w",
                                  format=tarfile.USTAR_FORMAT) as archive:
                    for file in sorted(payload.rglob("*")):
                        if not file.is_file():
                            continue
                        path = PurePosixPath(file.relative_to(payload)).as_posix()
                        entry = tarfile.TarInfo(path)
                        entry.mode = 0o644
                        entry.size = file.stat().st_size
                        with file.open("rb") as stream:
                            archive.addfile(entry, stream)
        result[platform] = asset_record(bundle)
    return {"bundleMode": bundle_mode, "targets": targets, "platforms": result}


def build_project(args, assets):
    raw, manifest = read_manifest(ROOT)
    validate_schema(ROOT, "plugin-manifest", manifest)
    backend = (ROOT / "backend").is_dir()
    web = (ROOT / "web").is_dir()
    desktop = (ROOT / "desktop").is_dir()
    if not (backend or web or desktop):
        require(not args.platform, "--platform requires a backend component")
        require(not manifest_components(manifest), "No sources found for the declared components")
        with release_stage(ROOT, assets):
            pass
        print(f"Validated release identity for {manifest['id']}@{manifest['version']} (manifest-only)")
        return
    require(backend or not args.platform, "--platform requires a backend component")
    require(desktop or not args.desktop_platform, "--desktop-platform requires a desktop component")
    with release_stage(ROOT, assets) as (stage, owned):
        if desktop:
            bundle_mode = desktop_bundle_mode(manifest)
            manifest["bundleMode"] = bundle_mode
            manifest["runtime"] = {"mode": EXECUTABLE_MODE, "bundleMode": bundle_mode}
        else:
            manifest["runtime"] = {"mode": EXECUTABLE_MODE}
            manifest.pop("bundleMode", None)
        previous_desktop = (manifest.get("components") or {}).get("desktop") or {}
        components = {}
        if backend:
            platforms = tuple(dict.fromkeys(args.platform or DEFAULT_PLATFORMS))
            components["backend"] = build_backend(manifest, platforms, stage, selected_slot(manifest))
        if web:
            components["web"] = build_web(manifest, stage)
        if desktop:
            targets = previous_desktop.get("targets", list(DESKTOP_TARGETS))
            platforms = tuple(dict.fromkeys(args.desktop_platform or DEFAULT_DESKTOP_PLATFORMS))
            web_source = stage / "site" if web else None
            components["desktop"] = build_desktop(
                manifest, stage, platforms, bundle_mode, targets, web_source,
            )
        manifest["components"] = components
        manifest_components(manifest)
        validate_schema(ROOT, "plugin-manifest", manifest)
        final = json_bytes(manifest)
        names = [artifact.name for artifact in stage.iterdir() if artifact.is_file()]
        if final != raw:
            with tempfile.NamedTemporaryFile(dir=ROOT, prefix=".soha-manifest-", delete=False) as output:
                manifest_temp = Path(output.name)
                try:
                    output.write(final)
                    output.close()
                    manifest_temp.chmod((ROOT / MANIFEST).stat().st_mode & 0o777)
                    publish_assets(ROOT, assets, stage, names, owned,
                                   lambda: manifest_temp.replace(ROOT / MANIFEST))
                finally:
                    manifest_temp.unlink(missing_ok=True)
        else:
            publish_assets(ROOT, assets, stage, names, owned)
    print(f"Built {manifest['id']}@{manifest['version']} release assets in {assets}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init", help="create a new author source directory")
    init.add_argument("directory", type=Path)
    init.add_argument("--variant", "--mode", dest="variant", choices=VARIANTS, required=True)
    init.add_argument("--slot", choices=SLOTS, help="standard capability slot for this plugin")
    init.add_argument("--id", required=True)
    init.add_argument("--name", required=True)
    init.add_argument("--publisher", required=True)
    init.add_argument("--version", default="0.1.0")
    build = commands.add_parser("build", help="build components and update the root manifest")
    build.add_argument("--platform", action="append", help="repeatable GOOS/GOARCH (default: linux/amd64 and linux/arm64)")
    build.add_argument("--desktop-platform", action="append",
                       help="repeatable desktop GOOS/GOARCH (default: macos/arm64, windows/amd64, linux/amd64)")
    sign = commands.add_parser("sign", help="sign a built and committed release")
    sign.add_argument("--private-key", type=Path, required=True)
    verify = commands.add_parser("verify", help="verify a release using an independently trusted public key")
    verify.add_argument("--trusted-key", type=Path, required=True)
    for command in (build, sign, verify):
        command.add_argument("--assets-dir", type=Path, default=ROOT / "release")
    for command in (sign, verify):
        command.add_argument("--repository", required=True)
        command.add_argument("--commit", required=True)

    args = parser.parse_args()
    try:
        if args.command == "init":
            init_project(args)
            return 0
        assets = assets_path(ROOT, args.assets_dir, writing=args.command != "verify")
        if args.command == "build":
            build_project(args, assets)
        elif args.command == "sign":
            fingerprint = sign_release(ROOT, assets, args.repository, args.commit, args.private_key)
            print(f"Signed {args.commit} with publisher SHA-256 {fingerprint}")
        else:
            fingerprint = verify_release(ROOT, assets, args.repository, args.commit, args.trusted_key)
            print(f"Verified {args.commit} with publisher SHA-256 {fingerprint}")
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
