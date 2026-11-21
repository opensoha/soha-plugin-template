# Soha Plugin Template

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

## 中文

使用 **Use this template** 创建自己的插件仓库。修改根目录的 `plugin.manifest.json`，填写唯一的插件 ID、发布者、显示名称和版本。模板以 `manifest-only` 模式声明一个 AI 技能包。

使用 Node.js 22 或更新版本运行 `npm ci --ignore-scripts` 和 `npm test`，校验清单并输出原始字节的 SHA-256。将提交推到公开 GitHub 仓库。使用支持仓库直装的 Soha 构建，把 CLI 的 `local` profile 指向自己的实例，再替换上方命令里的仓库地址。确认前核对固定提交和摘要，手动启用后即可查看该插件注册的扩展。修改已发布内容时发布新版本，申请收录可参考 [OpenSoha Marketplace](https://github.com/opensoha/soha-marketplace)。

Licensed under [Apache-2.0](./LICENSE).
