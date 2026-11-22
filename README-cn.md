# Soha 插件模板

[English](./README.md)

在根目录维护唯一的 [`plugin.manifest.json`](./plugin.manifest.json)，统一声明插件 ID、版本和发布制品。使用 Python 3.10 或更新版本从本模板生成独立作者仓库。

```sh
python3 plugin.py init ./my-plugin --variant go+web \
  --id example.my-plugin --name 'My Soha Plugin' --publisher example --version 0.1.0
```

| 结构 | 内容 | 组件工具链 |
| --- | --- | --- |
| `manifest` | 声明式 AI 技能包清单 | 准备发布和签名无需组件工具链。原有 Schema 校验使用 Node.js 22+。 |
| `go` | `backend/` 中的 Go 存储驱动 | Go 1.27.4 或更新版本 |
| `web` | `web/` 中的沙箱静态诊断页 | Node.js 22+ 和 npm |
| `go+web` | 共用同一个插件 ID 和版本的 Go 驱动与 Web 页面 | Go 与 Node.js/npm |

在作者仓库执行下列命令，安装构建、签名和验签所需的 Python 依赖。安装后，工具使用[随模板保存的 Soha Schema](./schemas/README.md) 离线验证。签名和验签还需要 Git 以及支持 Ed25519 的 OpenSSL 3 或更新版本。

```sh
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r requirements.txt
```

## 声明式插件

可选择 **Use this template** 后直接使用根清单，也可生成 `manifest` 结构。编辑插件 ID、显示名称、发布者、版本和扩展声明。

安装 Node.js 22 或更新版本，运行以下命令校验清单并输出其原始字节的 SHA-256。

```sh
npm ci --ignore-scripts
npm test
```

将提交推送到自己的公开 GitHub 仓库。使用支持仓库直装的 Soha 版本，把 CLI 的 `local` profile 指向自己的实例，再用实际仓库地址替换下面的示例。

```sh
soha plugin install --profile local --repository https://github.com/owner/repository
```

确认安装前核对固定提交和摘要。手动启用后，即可在 Soha 中查看插件注册的扩展。纯清单也可以按下文签名，制品清单为空。

## 构建可执行制品

在生成的作者仓库目录执行。依赖安装命令仅在选择了相应组件时执行。

```sh
(cd backend && GOWORK=off go mod tidy)
(cd web && npm install --ignore-scripts)
python3 plugin.py build --platform linux/amd64 --platform linux/arm64
```

仅 Web 或纯清单结构直接运行 `python3 plugin.py build`。Go 默认构建 `linux/amd64` 和 `linux/arm64`，可以重复传入 `--platform` 添加 `darwin/arm64` 等目标。构建使用 `GOWORK=off`，关闭 CGO 和 VCS 版本标记，并将根清单中的 ID 与版本注入二进制。前端构建将相同身份注入页面，打包静态文件和浏览器 SDK 模块，确保压缩包根目录有 `index.html`。请只把可公开的素材放入 `web/public/`。工具直接检查归档内容，最多允许 4,096 个条目和 256 MiB 解压后的 tar 数据。

模板固定 Go Contracts `v0.2.3-rc.1` 和 `@opensoha/plugin-ui-sdk@0.1.0-rc.1`。当前候选版本使用本地暂存分发。公开发行后可直接通过上述依赖命令从公开注册表获取。将所选组件的 `backend/go.sum` 和 `web/package-lock.json` 提交进作者仓库。后续可在 `web/` 执行 `npm ci --ignore-scripts` 复用锁文件。

Go 样例在容器 `demo` 的空前缀下提供一个只读对象 `hello.txt`。连接测试需要读写权限，因此样例返回 `access_denied`。接入实际存储连接前，请将样例操作替换成真实供应商实现。

Web 样例在宿主的 `sandbox="allow-scripts"` iframe 内运行。静态 JavaScript 模块需允许来自不透明来源的 CORS 请求，例如静态资源不使用凭据时返回 `Access-Control-Allow-Origin: *`。联调预览时，在宿主使用 SDK 的 `preparePluginFrame` 准备已验证的入口地址，允许 `demo.ping` 动作并返回 JSON 响应。页面同步宿主主题与语言，并显示已授权动作的结果。

## 签名并验证发布

1. 先构建。工具将制品的 SHA-256 和字节长度写入根清单，并把对应制品保存到 `release/`。如果生成的作者目录尚未初始化 Git，执行 `git init`。提交最终清单及作者源码，将发布标签指向该提交。使用相同工具链和锁文件可在提交后复现构建。
2. 一次性生成 Ed25519 密钥。私钥存放于作者仓库和发布制品目录之外。下面示例使用新的密钥目录。

   ```sh
   mkdir -m 700 "$HOME/soha-plugin-keys"
   openssl genpkey -algorithm ED25519 -out "$HOME/soha-plugin-keys/private.pem"
   openssl pkey -in "$HOME/soha-plugin-keys/private.pem" -pubout \
     -out "$HOME/soha-plugin-keys/trusted-public.pem"
   ```

3. 在干净工作树中对当前提交签名，并用从独立可信渠道取得的公钥验签。仓库地址使用自己的小写 GitHub HTTPS 地址。

   ```sh
   repository=https://github.com/owner/repository
   commit=$(git rev-parse HEAD)
   python3 plugin.py sign --repository "$repository" --commit "$commit" \
     --private-key "$HOME/soha-plugin-keys/private.pem"
   python3 plugin.py verify --repository "$repository" --commit "$commit" \
     --trusted-key "$HOME/soha-plugin-keys/trusted-public.pem"
   ```

   验证器使用下载目录之外另行提供的受信公钥，验证声明原始字节，并核对声明中的仓库、提交、插件 ID、版本、清单原始字节摘要和完整组件清单。随后验证声明中的制品字节。可以用 `--assets-dir` 指定下载目录。如需指定自定义构建和签名目录，请选择源码及 Git 元数据目录之外的新目录或空目录，并放在 Git 工作树之外或加入 `.gitignore`。构建和签名工具使用本地归属记录识别此前生成的文件。
4. 将已提交清单中列出的制品和 `sign` 生成的三个文件附加到该标签对应的 GitHub Release。

   - `soha-plugin-attestation.json`
   - `soha-plugin-attestation.sig`（64 字节原始签名）
   - `soha-plugin-publisher.pem`（用于信任确认的候选公钥）

安装可执行插件需要支持签名制品的 Soha 版本。修改已发布内容时请发布新版本。申请官方收录可参考 [OpenSoha 插件市场](https://github.com/opensoha/soha-marketplace)。

本模板采用 [Apache-2.0](./LICENSE) 许可证。
