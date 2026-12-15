# 发布 Liji 桌面版

每次发布使用新的 `主版本.次版本.修订号`。修复问题增加修订号，增加兼容功能增加次版本，发生不兼容变化时增加主版本。开发中的提交通过 Git 提交号区分。

1. 修改 [core/liji_version.py](../core/liji_version.py) 中的 `__version__`。在 [CHANGELOG.md](../CHANGELOG.md) 顶部添加对应的 `## v主版本.次版本.修订号 · YYYY-MM-DD` 段，写明新功能、修复、已知限制以及升级方法。该段也是正式版说明。
2. 在新的 Python 3.12 虚拟环境中运行 `python -m pip install -r requirements-build.txt`、`python tools/release.py` 和 `python -m pytest tests -q`。如需本机便携包，运行 `python tools/build_desktop.py`。打包目录是 `dist/packages/`。Windows 安装程序在 CI 中通过 NSIS 生成。
3. 合并到 main 后，在 [Desktop release](https://github.com/wu5-lin/liji/actions/workflows/desktop.yml) 选择 **Run workflow**。默认仅测试和打包。勾选 **Publish** 后，成功的构建会创建正式版和同名标签。也可以直接推送匹配版本号的 `v*` 标签。两种方式择一。
4. 五个平台均通过回归和打包程序自检后，发布任务才会核验六个文件，生成 `SHA256SUMS.txt` 并发布。失败时查看首个失败步骤。发布前确认说明、版本、目标提交和文件无误。已发布版本的修复应使用新版本号。

发布只包含代码、说明、合成示例和编译产物。禁止上传真实研究图像、个人配置和实验结果。
