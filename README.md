# Soha Plugin Template

[简体中文](./README-cn.md)

Keep one root [`plugin.manifest.json`](./plugin.manifest.json) as the source for your plugin ID, version and release assets. This is Template v2 with six canonical engineering states and five standard capability slots. Generate an independent author repository with Python 3.10 or later:

```sh
python3 plugin.py init ./my-plugin --variant fullstack --slot storage.driver \
  --id example.my-plugin --name 'My Soha Plugin' --publisher example --version 0.1.0
```

| Variant | Contents | Component toolchain |
| --- | --- | --- |
| `manifest-only` | Declarative `skills`, `mcpPresets`, `dshHooks` and `extensions`; no executable components | None for release tools; Node.js 22+ for the schema test |
| `backend-only` | Slot-aware Go subprocess starter in `backend/`, standard `configSchema` form and `capabilities.slots[]` | Go 1.27.4 or later |
| `web-only` | Sandboxed iframe UI in `web/` using `@opensoha/plugin-ui-sdk` | Node.js 22+ and npm |
| `fullstack` | Backend, Web and slot declarations under one signed release | Go and Node.js/npm |
| `app-dynamic` | `bundleMode: "dynamic"`, hot-mounted lightweight Web UI and desktop descriptors; no `soha-app` repackaging | Node.js 22+ and npm |
| `app-bundled` | `bundleMode: "packaged"`, heavy native desktop scaffold and three-target manifests for signed enterprise `soha-app` bundles | Node.js 22+ and your native builder |

Legacy names remain accepted: `manifest` → `manifest-only`, `go` → `backend-only`, `web` → `web-only`, and `go+web` → `fullstack`. `--mode` is an alias for `--variant`.

The optional `--slot` flag accepts `storage.driver`, `ai.auth-provider`, `observe.signal-provider`, `identity.credential-broker`, or `network.proxy-engine`. Backend-capable variants default to `storage.driver`. The scaffolder maps each slot to its subprocess protocol and `x-soha-test-connection-action` instead of assuming object storage.

Run these commands in the author repository to install the Python requirements for build, sign, and verify. The tools then use the [bundled Soha schemas](./schemas/README.md) offline. Signing and verification also require Git and OpenSSL 3 or later with Ed25519 support.

```sh
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r requirements.txt
```

## Declarative plugins

Select **Use this template** to use the root manifest directly, or generate `manifest-only`. Edit the ID, display name, publisher, version and declarative contributions. The canonical manifest declares `capabilities.skills`, `capabilities.mcpPresets`, and `capabilities.dshHooks`, with `assets` and `extensionPoints` compatibility. Declarative plugins have no `components` and remain installable without executable assets. With Node.js 22 or later, validate the manifest and print its raw-byte SHA-256.

```sh
npm ci --ignore-scripts
npm test
```

Push the committed manifest to a public GitHub, Gitea, or GitLab repository. Repository installation uses your compatible Soha instance and CLI profile.

```sh
soha plugin install --profile local --repository https://git.example.com/owner/repository
```

Review the pinned commit and checksum before confirming. Enable the installed plugin to use its extension in Soha. You can also sign a declarative release using the steps below, with an empty component inventory.

## Build executable assets

Run the following commands from the generated author directory. Run each dependency command only if you generated its component.

```sh
(cd backend && GOWORK=off go mod tidy)
(cd web && npm install --ignore-scripts)
python3 plugin.py build --platform linux/amd64 --platform linux/arm64
```

For a Web-only or manifest-only plugin, run `python3 plugin.py build` without platform flags. The Go defaults are `linux/amd64` and `linux/arm64`. To add a target such as `darwin/arm64`, pass an additional `--platform`. The build uses `GOWORK=off`, disables CGO and VCS stamping, and injects the root manifest's ID and version into the binary. Backend component output contains only `driverId`, the selected slot's canonical `protocol`, and `platforms`; the slot itself stays in `capabilities.slots`.

Desktop variants also build deterministic release archives:

```sh
python3 plugin.py build \
  --desktop-platform macos/arm64 --desktop-platform windows/amd64 --desktop-platform linux/amd64
```

`app-dynamic` keeps `runtime.bundleMode` and `components.desktop.bundleMode` set to `dynamic`; its Web UI is hot-mounted and the descriptors target `macos`, `windows`, and `linux`. `app-bundled` uses `packaged`; replace the placeholder native builder under `desktop/` with the signed enterprise `soha-app` bundle build. Both variants declare desktop artifacts under `components.desktop.platforms`, and `sign`/`verify` attest every desktop asset.

The Web archive has `index.html` at its root. The build injects the same identity into the page and packages its public files and the browser SDK modules. Keep only public assets under `web/public/`. The starter calls `connectPlugin`, applies live `--soha-*` theme, locale, palette, and token updates, and invokes only the allow-listed `demo.ping` action. The tool checks Web archives without extracting them, allowing up to 4,096 entries and 256 MiB of decompressed tar data.

The template pins Go Contracts `v0.2.3-rc.1` and `@opensoha/plugin-ui-sdk@0.1.0-rc.1`. These versions are staged locally for this candidate. Once published, the normal Go and npm dependency commands will retrieve them from the public registries. Commit `backend/go.sum` and `web/package-lock.json` for the components you use. For subsequent Web builds use `npm ci --ignore-scripts` in `web/`.

The Go starter exposes one read-only object, `hello.txt`, in container `demo` with no binding prefix. Its test-connection action returns `access_denied` because a successful test requires read and write access. Replace the demo operations with your own provider implementation before using the starter as a storage connection.

The Web starter loads in a host iframe with `sandbox="allow-scripts"`. Serve JavaScript modules in the asset bundle with CORS enabled for requests from the frame's opaque origin, for example with `Access-Control-Allow-Origin: *` on non-credentialed static assets. For an integration preview, prepare the verified entry URL with the host SDK's `preparePluginFrame`, allow `demo.ping`, and return a JSON response. The page uses the host's theme and language and reports the result of the authorized action.

## Sign and verify a release

1. Build first. The command writes SHA-256 digests and byte lengths into the root manifest and places the exact asset bytes in `release/`. Run `git init` if the generated author directory is new. Commit the final manifest and author source, then point the release tag at that commit. Keep the same toolchain and dependency locks to reproduce the artifacts after committing.
2. Generate an Ed25519 key once. Keep the private key outside the author repository and release directory. The command below assumes a new key directory.

   ```sh
   mkdir -m 700 "$HOME/soha-plugin-keys"
   openssl genpkey -algorithm ED25519 -out "$HOME/soha-plugin-keys/private.pem"
   openssl pkey -in "$HOME/soha-plugin-keys/private.pem" -pubout \
     -out "$HOME/soha-plugin-keys/trusted-public.pem"
   ```

3. Sign the current commit from a clean checkout and verify with an independently trusted public key. Use the lowercase HTTPS URL of your own GitHub, self-hosted Gitea, or GitLab repository. Trailing `.git`, credentials, query strings, fragments, and dot segments are rejected.

   ```sh
   repository=https://git.example.com/owner/repository
   commit=$(git rev-parse HEAD)
   python3 plugin.py sign --repository "$repository" --commit "$commit" \
     --private-key "$HOME/soha-plugin-keys/private.pem"
   python3 plugin.py verify --repository "$repository" --commit "$commit" \
     --trusted-key "$HOME/soha-plugin-keys/trusted-public.pem"
   ```

   The verifier uses the trusted key supplied separately from the download. It checks the exact attestation bytes and compares the signed repository, commit, plugin ID, version, raw manifest digest, and complete component inventory with your pinned checkout. It then checks the declared asset bytes. Pass `--assets-dir` to verify from a different download directory. To use a custom build and signing directory, choose a new or empty directory outside the sources and Git metadata, and keep it outside the Git checkout or add it to `.gitignore`. Build and sign use a local ownership marker to recognize their previous output.
4. Attach the assets named in the committed manifest, including Web and desktop archives, and all three files generated by `sign` to the release for that tag.

   - `soha-plugin-attestation.json`
   - `soha-plugin-attestation.sig` (64 raw bytes)
   - `soha-plugin-publisher.pem` (candidate public key for trust approval)

Executable plugins need a Soha version that supports signed packages. Publish a new plugin version when released content changes. To request official listing, follow the [OpenSoha Marketplace contribution instructions](https://github.com/opensoha/soha-marketplace).

## Release CI templates

`starter/ci/` contains ready-to-use GitHub Actions, Gitea Actions, and GitLab CI templates for multi-platform builds plus Ed25519 signing and verification. Generated author repositories also copy them to `ci/`. Configure `SOHA_PLUGIN_PRIVATE_KEY` and `SOHA_PLUGIN_PUBLIC_KEY` as protected secrets, set `SOHA_REPOSITORY_URL` when the provider does not expose a canonical lowercase HTTPS URL, and copy the selected provider file into its normal workflow location after building and committing the manifest locally. Each workflow requires the rebuild to reproduce that manifest byte-for-byte, then signs the tag commit so the attestation always binds to an existing clean Git commit.

Licensed under [Apache-2.0](./LICENSE).
