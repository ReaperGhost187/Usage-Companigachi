# Third-party notices

This is a private community beta candidate. Each notice below applies to its own component. No license is granted here for third-party artwork, marks, or code; the original software license is in the repository root.

## Desktop companion

- **Qt, PySide6 Essentials and Shiboken6 6.11.3** © The Qt Company Ltd. and contributors. The companion uses the shared Qt libraries through [Qt for Python](https://github.com/pyside/pyside-setup/tree/v6.11.3) under the GNU Lesser General Public License version 3. The upstream [LGPL](https://github.com/pyside/pyside-setup/blob/v6.11.3/LICENSES/LGPL-3.0-only.txt) and [GPL](https://github.com/pyside/pyside-setup/blob/v6.11.3/LICENSES/GPL-3.0-only.txt) texts are included as [LGPL-3.0-only.txt](LGPL-3.0-only.txt) and [GPL-3.0-only.txt](GPL-3.0-only.txt). Users may replace the LGPL libraries with compatible modified versions and reverse engineer the application to debug those modifications.
- [Qt-6.11.3-attributions.txt](Qt-6.11.3-attributions.txt) collects upstream notices for Shiboken, [Qt Base](https://github.com/qt/qtbase/tree/v6.11.3), [Qt SVG](https://github.com/qt/qtsvg/tree/v6.11.3) and [Qt Image Formats](https://github.com/qt/qtimageformats/tree/v6.11.3). The file includes optional components and links back to each attribution.
- **pySerial 3.5** © 2001–2020 Chris Liechti. The [BSD 3-Clause notice](pyserial-3.5-BSD-3-Clause.txt) comes from [pySerial v3.5](https://github.com/pyserial/pyserial/blob/v3.5/LICENSE.txt).
- **CPython, PyInstaller and pyinstaller-hooks-contrib** provide the interpreter, bootloader and packaging hooks. The build script collects their notices from the build environment when available. Verify them in the packaged app.

## Firmware and artwork

- **Chakra Petch** © 2018 The Chakra Petch Project Authors. The bitmap glyphs in `firmware/UsageTracker/fonts.h` derive from [Chakra Petch](https://github.com/m4rc1e/Chakra-Petch) under the [SIL Open Font License 1.1](Chakra-Petch-OFL.txt). The generated header is included. The original font conversion script is absent.
- **Waveshare** supplied the panel initialization sequence adapted in `firmware/UsageTracker/st7701_init.h` from its ESP32-S3-Touch-LCD-2.8C demo. Check the demo archive for reuse terms and required notices before sharing.
- **Pet designs and brand names** draw on third-party references. Review permission for each design, icon, name, screenshot and preview before distributing the artwork. Replace any assets without clear rights.

## Before distributing a build

1. Check the exact modules, plugins and bundled runtime files on each platform against their notices. Review the Arduino ESP32 core, ArduinoJson and linked firmware components separately.
2. Prepare matching sources and build instructions for the LGPL components, including any changes. Verify that users can replace the libraries in the actual package. Keep the notices available with each build.
3. Resolve the demo and artwork questions above. Choose terms for the original code before any public release.
