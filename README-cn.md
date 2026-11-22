# Soha 插件模板

[English](./README.md)

使用 **Use this template** 创建自己的插件仓库。修改根目录的 [`plugin.manifest.json`](./plugin.manifest.json)，填写唯一的插件 ID、发布者、显示名称和版本。模板以 `manifest-only` 模式声明一个 AI 技能包。

安装 Node.js 22 或更新版本，运行以下命令校验清单并输出其原始字节的 SHA-256。

```sh
npm ci --ignore-scripts
npm test
```

将提交推送到自己的公开 GitHub 仓库。使用支持仓库直装的 Soha 版本，把 CLI 的 `local` profile 指向自己的实例，再用实际仓库地址替换下面的示例。

```sh
soha plugin install --profile local --repository https://github.com/OWNER/REPOSITORY
```

确认安装前核对固定提交和摘要。手动启用后，即可在 Soha 中查看插件注册的扩展。修改已发布内容时请发布新版本。申请官方收录可参考 [OpenSoha 插件市场](https://github.com/opensoha/soha-marketplace)。

本模板采用 [Apache-2.0](./LICENSE) 许可证。
