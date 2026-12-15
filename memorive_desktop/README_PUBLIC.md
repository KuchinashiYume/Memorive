# Memorive v3.00

可查证、可接续的本地研究工作台。

[中文](../README.zh-CN.md) · [English](../README.en.md) · [日本語](../README.ja.md)

[下载与版本](https://github.com/KuchinashiYume/Memorive/releases) · [使用指南](product/desktop/help/zh-CN/manual.md) · [设计文档](product/desktop/help/zh-CN/design.md) · [问题反馈](https://github.com/KuchinashiYume/Memorive/issues)

Memorive（简称 memo）是一款 Windows 桌面程序。论文、网页对话和笔记放进来，AI 把论文做成文献卡片，需要时再写分析，每一条都能点回原文；提问时，回答里的引用能打开原文核对；你确认过的结论存进知识库，下一次提问就能用上。Claude Code、Codex 等 Agent 接上以后，也能查这些资料、做卡片。

功能和用法看[使用指南](product/desktop/help/zh-CN/manual.md)，这一版改了什么看[发布说明](RELEASE_NOTES.md)，安装看[安装与更新](INSTALL.md)。这一页留给拿到源码的人。

## 源码里有什么

| 位置 | 内容 |
| --- | --- |
| `source/memorive/` | 业务代码：桌面、文档处理、研究问答、会话、模型、考试、底座 |
| `ui/` | 界面源文件，合成一张网页 |
| `product/desktop/` | 程序入口、随程序的帮助 |
| `integrations/` | Obsidian 和 Zotero 插件、研究 Skill、开发者接口和给 Agent 的指南 |
| `installer/` | 安装器、启动器和更新助手 |
| `tests/`、`tools/` | 测试；构建、打包和清单工具 |

从源码构建见[构建说明](BUILDING.md)，改代码前读[开发说明](DEVELOPING.md)，资料文件夹里的文件格式见 [DATA_FILES.md](DATA_FILES.md)（都是英文）。

## 数据

资料和设置保存在本机。使用云端模型或外部检索时，相关内容会发给你选的服务；接上的 Agent 读到的内容由它自己的模型处理。API Key 存在 Windows 凭据管理器里。模型的回答和引用都可能出错，重要的内容请对照原文。

## 开发方式

项目自身的代码由 **OpenAI Codex** 与 **Anthropic Claude Code** 生成、修改和迭代；项目发起者负责需求、产品设计与测试验收，未亲自编写代码。第三方组件保留其各自作者的署名与许可。

## 许可与角色素材

项目自身代码采用 [MIT](../LICENSE)，适用范围见[许可说明](LICENSING.md)。作者鼓励个人学习、研究与非商业使用，这一倡议不增加代码许可证的限制。

部分角色图像是参考《Blue Archive》的 AI 辅助二次创作。Memorive 是非官方个人项目，与 Nexon、Nexon Games 或 Yostar 无关联；原角色、名称和标识的权利归各自权利人所有。桌宠、表情和角色图标单独适用[素材声明](ASSET_NOTICE.md)，第三方组件见[第三方说明](THIRD_PARTY_NOTICES.md)。
