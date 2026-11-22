# Soha Plugin Template

[简体中文](./README-cn.md)

Select **Use this template** to create a repository for your plugin. Edit the root `plugin.manifest.json` and give it a unique plugin ID, publisher, display name, and version. The starter declares one AI skill pack and uses `manifest-only` mode.

Install Node.js 22 or later, then validate the manifest and print its raw-byte SHA-256:

```sh
npm ci --ignore-scripts
npm test
```

Push your commit to a public GitHub repository. To try repository installation with a compatible Soha build, point the `local` CLI profile to your instance and run:

```sh
soha plugin install --profile local --repository https://github.com/OWNER/REPOSITORY
```

Confirm after reviewing the pinned commit and checksum. Enable the installed plugin to observe its extension in Soha. Publish a new manifest version when changing released content. To request official listing, follow the [OpenSoha Marketplace contribution instructions](https://github.com/opensoha/soha-marketplace).

Licensed under [Apache-2.0](./LICENSE).
