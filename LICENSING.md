# Licensing scope

See [Memorive licensing scope](memorive_desktop/LICENSING.md). From v2.00 Memorive's own code uses the [MIT License](LICENSE); versions 1.x keep the AGPL-3.0-only they were published under. Character artwork is excluded from the code license.

Two folders keep AGPL-3.0-only, each with its own LICENSE:

- `memorive_pdf/`: Memorive-PDF, a separate program that converts some PDFs with PyMuPDF. Memorive runs without it, and its package contains neither it nor PyMuPDF. The tables of old fonts it uses are Memorive's and MIT.
- `memorive_console/`: the Test Console, in this version. Its [separate notice](memorive_console/NOTICE.txt) identifies the console icon's original artist and explains its rights limitations. This icon is not covered by the desktop application's AI-generated-artwork description. The console's dependencies have their own [license inventory](memorive_console/THIRD_PARTY_NOTICES.md).

Memorive Test Console supports modifying and testing the application in temporary sessions. Test results describe only the selected executable, configuration, and scenarios; they do not certify general quality or security.
