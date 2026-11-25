# Memorive 许可范围

从 v2.00 起，Memorive 的代码改用 MIT 许可证（作者 2026-11-23 决定），角色素材单独声明。v1.x 各版本仍按发布时的 AGPL-3.0-only。

## 自有软件代码

本公开源码集合中，项目作者有权授权的软件代码采用 **MIT License**，全文见 [LICENSE](LICENSE)，版权行是 `Copyright (c) 2026 KuchinashiYume`。可以使用、修改、再分发，包括商业用途，保留版权和许可声明就行。

仓库里有两个文件夹另有许可，各带自己的 LICENSE：

| 文件夹 | 许可 |
| --- | --- |
| `memorive_pdf/`（Memorive-PDF） | AGPL-3.0-only。它是单独的程序，用 PyMuPDF 转换旧字体的论文和 PDFium 打不开的文件。主程序没有它也能用，主程序的安装包里没有它，也没有 PyMuPDF。它用的旧字体字形表是 Memorive 的，按 MIT |
| `memorive_console/`（测试控制台） | 这一版仍是 AGPL-3.0-only |

已有文件中的版权与第三方许可声明保留。此处不对仓库外的历史工程、其他作者的代码或素材声称新增授权。

## 角色图像

v2.00 以前版本的桌宠、表情、头像、角色图标，以及截图中的同类图像，单独适用 [ASSET_NOTICE.md](ASSET_NOTICE.md)，不纳入上述代码许可。自 v2.00 起，桌宠和表情是颜文字，图标是书页 M 标志，不含角色图像。动画、交互、窗口管理等程序代码仍属于代码范围。把图像嵌入 HTML、SVG 或 EXE，不会改变图像原有的权利归属。

## 第三方内容

第三方代码、依赖、字体及运行时保留其原有许可，见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。本项目不把 Microsoft Runtime 或第三方角色权利重新许可为 MIT。

## 作者倡议

作者鼓励个人学习、研究与非商业使用，不提供商业支持或服务保障。该倡议不限制 MIT 许可证已授予的权利。

素材的分发条件见 [ASSET_NOTICE.md](ASSET_NOTICE.md)。随发布的包带的考试题包也是 MIT，说明在 `EXAM_PACKS.md`。
