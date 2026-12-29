# Code signing policy · 代码签名政策

2026-12-29 · [Downloads / 下载](https://github.com/wu5-lin/liji/releases) · [Privacy / 隐私声明](PRIVACY.md)

## Current status / 当前状态

Liji v0.7.2 has unsigned Windows binaries, no Apple Developer ID signature or notarization for macOS, and no detached Linux signature. The maintainer has applied to SignPath Foundation. Approval is unconfirmed. Check the release notes for each version.

v0.7.2 的 Windows 文件尚未签名，macOS 版未经 Developer ID 签名或公证，Linux 版未提供独立签名。已提交 SignPath Foundation 申请，尚未确认获批。各版本以对应发布说明为准。

## Responsibilities / 职责

[wu5-lin](https://github.com/wu5-lin) maintains Liji, commits changes, reviews outside contributions and publishes releases. The same maintainer is the designated approver for future signing requests. GitHub Actions builds and tests the public source. The maintainer verifies the commit and package digests before publishing through the maintainer account.

维护者 wu5-lin 负责提交、外部贡献审查、版本发布和未来的签名审批。GitHub Actions 从公开代码构建并测试。维护者核对提交和安装包摘要后以本人账号发布。

If approved, each signing request will need manual review and approval, with multi-factor authentication on GitHub and SignPath. Only eligible Liji binaries built from reviewed source will be submitted. Third-party binaries retain their own provenance. For releases actually signed through the program, the attribution will be “Free code signing provided by [SignPath.io](https://about.signpath.io/), certificate by [SignPath Foundation](https://signpath.org/)”.

若获批准，GitHub 和 SignPath 账号须启用多因素认证。每次签名由维护者人工审批，只提交由已审查源码构建的合规 Liji 文件。第三方二进制文件不单独代签。仅在实际签名后使用上述署名。

## Verify downloads / 校验下载

Download the package and `SHA256SUMS.txt` from the same release. Compare the full SHA-256 for the matching filename. A checksum detects changes relative to the manifest. It cannot authenticate the publisher by itself.

从同一发布页下载文件和校验清单，按文件名核对完整摘要。把下方的 FILE 替换为实际下载路径。哈希用于检查文件一致性，无法单独证明发布者身份。

| Platform | Command |
|---|---|
| Windows PowerShell | `Get-FileHash -Algorithm SHA256 -LiteralPath 'FILE'` |
| macOS | `shasum -a 256 'FILE'` |
| Linux | `sha256sum 'FILE'` |

If a digest differs, stop and [report it privately](SECURITY.md). 校验失败请停止运行并[私下报告](SECURITY.md)。

## Build provenance

After this change, successful desktop workflows on main attest the package files
after archive verification. Check a downloaded archive with
`gh attestation verify FILE --repo wu5-lin/liji --signer-workflow wu5-lin/liji/.github/workflows/desktop.yml`.
Check the source commit against the release tag. This does not replace OS signing
or apply retroactively to existing packages.

主分支后续桌面构建会在归档检查成功后生成来源证明。用上面的命令验证下载包，
并核对提交与发行标签。已有安装包不会自动补签，系统签名仍需单独完成。
