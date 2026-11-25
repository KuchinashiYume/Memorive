# Memorive 代码许可采用记录

| 时间 | 决定 |
| --- | --- |
| 2026-09-25 | 作者：“同意采用 AGPL-3.0，素材单独声明”。v1.x 各版本按 AGPL-3.0-only 发布，不变 |
| 2026-11-23 | 作者：从 v2.00 起主体改用 MIT，版权行 `Copyright (c) 2026 KuchinashiYume`；用 PyMuPDF 的部分拆成单独的组件 Memorive-PDF，按 AGPL-3.0 |
| 2026-11-25 | 作者：Memorive-PDF 只放在发布页，安装器和程序里都没有下载入口 |

现行的范围见 [LICENSING.md](LICENSING.md)，全文见 [LICENSE](LICENSE)。第三方内容保留原许可；角色素材另见 [ASSET_NOTICE.md](ASSET_NOTICE.md)。保留本文件名以兼容已有引用。

## 为什么能改

- v1.x 用 PyMuPDF、PyMuPDF4LLM 和 PyMuPDF Layout 读 PDF，三者都是 AGPL（另有商业许可），所以整个程序按 AGPL 发布。
- v2.00 的主程序改用 pypdfium2 和 PDFium（BSD-3-Clause／Apache-2.0）。旧字体的字形表和版面代码是自己的，和 PyMuPDF 的源码比过，没有成段相同的。
- PyMuPDF 只在 Memorive-PDF（`memorive_pdf/`）里。两个程序之间只有命令行和文件往来。打包主程序时会检查，包里有 PyMuPDF 就停。
- 主程序其余的依赖没有只按 GPL、AGPL 授权的：PyInstaller 是 GPL 带打包例外，它的 hooks 可选 Apache-2.0；certifi、orjson、tqdm 含 MPL-2.0，随包带许可原文。

## 作者的使用倡议

> Memorive 主要面向个人学习与研究，作者鼓励非商业使用。项目按现状提供，不提供商业支持或服务保障；使用和再分发权利以 LICENSE 为准。

该句是倡议，不限制许可证已授予的权利。
