# 发布 Liji 桌面版

每次发布使用新的 `主版本.次版本.修订号`。修复问题增加修订号，增加兼容功能增加次版本，发生不兼容变化时增加主版本。开发中的提交通过 Git 提交号区分。

1. 修改 [core/liji_version.py](../core/liji_version.py) 中的 `__version__`。在 [CHANGELOG.md](../CHANGELOG.md) 顶部添加对应的 `## v主版本.次版本.修订号 · YYYY-MM-DD` 段，写明新功能、修复、已知限制以及升级方法。该段也是正式版说明。
2. 在新的 Python 3.12 虚拟环境中运行 `python -m pip install -r requirements-build.txt`、`python tools/release.py` 和 `python -m pytest tests -q`。如需本机便携包，运行 `python tools/build_desktop.py`。打包目录是 `dist/packages/`。Windows 安装程序在 CI 中通过 NSIS 生成。
3. 用 `git var GIT_AUTHOR_IDENT` 和 `gh api user --jq .login` 核对本地提交身份和 GitHub 登录账号。作者邮箱应关联该账号，可用 GitHub 提供的隐私邮箱。推送 main 后，运行 `gh workflow run desktop.yml --ref main`，或在 [Desktop release](https://github.com/wu5-lin/liji/actions/workflows/desktop.yml) 手动触发。记录运行链接末尾的数字。
4. Actions 只读构建五个平台，运行回归和成品自检，校验六个文件并生成 `SHA256SUMS.txt`。成功后五天内，在同一提交的干净工作区运行 `python tools/publish_desktop.py 运行编号 --publish`。省略 `--publish` 只会下载和校验。下载目录为 `build/release-版本-运行编号/`。
5. 发布脚本使用触发工作流的本人账号，通过本机 GitHub CLI 创建草稿并上传附件，核对上传者和哈希后转为正式版。中断后可用原命令继续上传缺失附件。请勿把个人令牌写入仓库。已发布版本的修复应使用新版本号。

发布只包含代码、说明、合成示例和编译产物。禁止上传真实研究图像、个人配置和实验结果。

## 官网与签名

- 发布说明须标明各平台实际签名状态，并附上 [Code signing policy](https://github.com/wu5-lin/liji/blob/main/CODE_SIGNING.md) 和 [Privacy](https://github.com/wu5-lin/liji/blob/main/PRIVACY.md)。获得签名资格后，按政策逐次人工批准并在最终哈希生成前完成签名与验证。
- 发布后更新 [官网组件](https://github.com/wu5-lin/l.w-site/blob/main/src/components/Liji.astro) 中的版本和签名状态。截图只用合成测试图。运行 `npm run build`，核对中英文页面的六个文件名及 SHA-256 链接，再部署到个人网站。
