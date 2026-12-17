# Contributing to Liji · 参与贡献

Read the [code of conduct](CODE_OF_CONDUCT.md). Use [support](SUPPORT.md) for questions and [private reporting](SECURITY.md) for security issues. Contributions are distributed under the [MIT license](LICENSE).

欢迎提交修复、翻译、文档和测量测试。请阅读[行为准则](CODE_OF_CONDUCT.md)。使用问题见[帮助](SUPPORT.md)，漏洞请[私下报告](SECURITY.md)。项目采用 MIT 许可证。

## Local checks / 本地验证

Use Python 3.12 in an activated virtual environment. Run from the repository root.

使用 Python 3.12，激活虚拟环境后在仓库根目录运行。

```sh
python -m pip install -r requirements-dev.txt
python core/desktop.py
python -m pytest tests -q
```

For a focused change, run the relevant test file first, for example `python -m pytest tests/test_particle_edits.py -q`. See the [release guide](docs/RELEASING.md) for packaged builds.

小范围修改先运行相关测试。打包流程见[发布指南](docs/RELEASING.md)。

## Pull requests / 提交修改

- Explain the problem, expected outcome and checks performed. Keep the change focused and update both README languages for visible changes.
- For measurement changes include a deterministic synthetic fixture with known dimensions, units, expected values and justified tolerances. Describe any change to calibration, pixel boundaries or filtering.
- Use only material you may distribute. Do not commit personal settings, research images, experiment outputs, credentials or build products.

请说明问题、预期结果及测试方法。界面与使用说明应同步更新中英文。测量变更请提供尺寸已知、可重复生成的合成测试图，说明单位、预期值、容差依据和标定或边界规则变化。仅提交有权公开的材料，不上传个人配置、研究图片、实验结果、密钥或构建产物。
