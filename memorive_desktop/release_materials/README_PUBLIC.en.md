# Memorive v3.00

A local research workspace where you can verify findings and pick up where you left off.

[中文](../README.zh-CN.md) · [English](../README.en.md) · [日本語](../README.ja.md)

[Downloads and versions](https://github.com/KuchinashiYume/Memorive/releases) · [User Guide](product/desktop/help/en-US/manual.md) · [Design Document](product/desktop/help/en-US/design.md) · [Report an issue](https://github.com/KuchinashiYume/Memorive/issues)

Memorive, or memo, is a Windows desktop program. Bring in papers, web conversations, and notes. AI turns papers into cards, with an analysis when you want one, and every entry leads back to the original. Citations in answers open the original for checking. Conclusions you confirm go into the knowledge base and can be used in your next question. Agents such as Claude Code and Codex, once connected, can also look up this material and make cards.

For features and how to use them, read the [User Guide](product/desktop/help/en-US/manual.md). For what changed in this version, read the [release notes](RELEASE_NOTES.md). For installation, read [Installation and updates](INSTALL.md). This page is for readers of the source code.

## What the source holds

| Location | Contents |
| --- | --- |
| `source/memorive/` | Application code: desktop, document processing, Research Chat, sessions, models, exams, and the shared base |
| `ui/` | Source files of the interface, built into one web page |
| `product/desktop/` | Program entry points and the help shipped with the program |
| `integrations/` | Obsidian and Zotero plugins, the research Skill, the developer API, and the guide for Agents |
| `installer/` | Installer, launcher, and update assistant |
| `tests/`, `tools/` | Tests. Tools for building, packaging, and manifests |

To build from source, read the [build instructions](BUILDING.md). Before changing code, read the [developer guide](DEVELOPING.md). The file formats of the data folder are in [DATA_FILES.md](DATA_FILES.md).

## Data

Materials and settings are stored on your computer. Cloud models and external searches send the relevant material to the service you choose. What a connected Agent reads is processed by its own model. API keys are stored in Windows Credential Manager. Model answers and citations can be wrong. Compare important content with the original.

## How this project is developed

The project's own code was generated, modified, and iterated by **OpenAI Codex** and **Anthropic Claude Code**. The project initiator handled requirements, product design, and acceptance testing, and did not write the code. Third-party components retain their authors' attribution and licenses.

## License and character artwork

Project-specific code uses the [MIT License](../LICENSE); see the [licensing scope](LICENSING.md). The maintainer encourages personal learning, research, and non-commercial use. This preference adds no restrictions to the code license.

Some character images are AI-assisted fan creations inspired by Blue Archive. Memorive is an unofficial personal project, unaffiliated with Nexon, Nexon Games, or Yostar. Underlying characters, names, and marks belong to their respective rights holders. Desktop-pet images, expressions, and character icons are covered separately by the [asset notice](ASSET_NOTICE.md). Dependencies are listed in the [third-party notices](THIRD_PARTY_NOTICES.md).
