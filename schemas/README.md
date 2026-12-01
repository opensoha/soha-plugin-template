# Soha plugin schema snapshots

These are the Template v2 (Pack 04-A) schema snapshots. The manifest snapshot is the canonical OpenSoha plugin manifest schema: it declares slots under `capabilities.slots`, keeps `skills`/`mcpPresets`/`dshHooks` under `capabilities`, supports multi-slot backend protocols, and validates desktop `bundleMode`/`targets`/`platforms` plus HTTPS GitHub, Gitea, or GitLab repository attestations. The release tools load them locally. The attestation schema references the manifest schema, which references the companion-pack schema.

When syncing a later contract revision, obtain all three files from the same verified Soha revision or published Contracts artifact. Replace the snapshots together, record the new revision here, and rerun `python3 -m unittest discover -s tests`. Do not edit one JSON file without checking the other two references.
