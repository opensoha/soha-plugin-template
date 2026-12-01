# Packaged desktop starter

This scaffold targets signed enterprise `soha-app` custom bundle builds. Replace the placeholder builder in `build.mjs` with your native macOS, Windows and Linux packaging/signing pipeline. The release tool packages the desktop source and generated per-platform descriptor; CI signs the resulting assets with Ed25519.
