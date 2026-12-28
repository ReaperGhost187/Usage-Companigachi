"""Build the native desktop companion using CPython 3.13 on the target OS.

From the repository root with requirements-companion.txt installed, run
    python tools/build_companion.py

Windows builds dist/Usage Pulse/Usage Pulse.exe. Keep its whole folder.
macOS builds dist/Usage Pulse.app for the architecture of the running Python.
Both produce a platform-specific ZIP. Pass --smoke-test for an offscreen
check of the packaged program before archiving.
"""
import argparse
from importlib import metadata
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build" / "companion"
DIST = ROOT / "dist"
NAME = "Usage Pulse"


def target():
    machine = platform.machine().lower()
    if sys.version_info[:2] != (3, 13) or sys.implementation.name != "cpython" or sys.maxsize < 2**32:
        raise SystemExit("Use 64-bit CPython 3.13 and install requirements-companion.txt.")
    if sys.platform == "win32" and machine in ("amd64", "x86_64"):
        return "windows-x64"
    if sys.platform == "darwin" and machine in ("arm64", "x86_64"):
        return "macos-arm64" if machine == "arm64" else "macos-x64"
    raise SystemExit("Build natively on 64-bit Windows x86 or an Intel or Apple silicon Mac.")


def licenses():
    """Collect bundled component notices without including environment paths."""
    for name in ("PyInstaller", "pyinstaller-hooks-contrib"):
        package = metadata.distribution(name)
        for file in package.files or ():
            if file.name in ("COPYING.txt", "LICENSE") and ".dist-info" in file.parts[0]:
                yield Path(package.locate_file(file)), f"notices/{name}"
    for candidate in (Path(sys.base_prefix) / "LICENSE.txt",
                      Path(sys.base_prefix) / "lib/python3.13/LICENSE.txt"):
        if candidate.is_file():
            yield candidate, "notices/CPython"
            break


def app_icon():
    """Generate the shell icon from the same drawing used in the system tray."""
    sys.path.insert(0, str(ROOT / "hub"))
    from companion import QApplication, mark
    app = QApplication.instance() or QApplication(["icon", "-platform", "offscreen"])
    icon = BUILD / ("pulse.icns" if sys.platform == "darwin" else "pulse.ico")
    size = 512 if sys.platform == "darwin" else 256
    if not mark(size).pixmap(size, size).save(str(icon)):
        raise SystemExit("Could not generate app icon.")
    return icon


def freeze():
    cmd = [sys.executable, "-m", "PyInstaller", "--name", NAME, "--onedir",
           "--icon", str(app_icon()),
           "--windowed", "--noupx", "--noconfirm", "--clean", "--specpath", str(BUILD),
           "--workpath", str(BUILD / "work"), "--distpath", str(DIST)]
    # companion_feeds.py resolves its PowerShell helper alongside __file__.
    # Place the overview under the same docs/ path used by the GUI at runtime.
    assets = [(ROOT / "hub/read_desktop.ps1", "."), (ROOT / "docs/overview.png", "docs"),
              (ROOT / "notices", "notices"), *licenses()]
    for src, dest in assets:
        cmd.extend(["--add-data", f"{src}:{dest}"])
    if sys.platform == "darwin":
        cmd.extend(["--osx-bundle-identifier", "app.usagepulse.companion",
                    "--target-arch", platform.machine()])
    cmd.append(str(ROOT / "hub/companion.py"))
    subprocess.run(cmd, cwd=ROOT, check=True)
    if sys.platform == "darwin":
        bundle = DIST / (NAME + ".app")
        exe = bundle / "Contents/MacOS" / NAME
        resources = bundle / "Contents/Resources"
    else:
        bundle = DIST / NAME
        exe = bundle / (NAME + ".exe")
        resources = bundle / "_internal"
    for item in (exe, resources / "read_desktop.ps1", resources / "docs/overview.png",
                 resources / "notices/Chakra-Petch-OFL.txt", resources / "notices/PyInstaller/COPYING.txt"):
        if not item.is_file():
            raise SystemExit(f"Missing packaged file: {item}")
    return bundle, exe


def archive(bundle, exe, tag):
    archive_path = DIST / f"Usage-Pulse-{tag}.zip"
    if sys.platform == "darwin":
        # Preserve executable permissions, framework links and bundle metadata.
        subprocess.run(["/usr/bin/ditto", "-c", "-k", "--sequesterRsrc", "--keepParent",
                        bundle, archive_path], check=True)
    else:
        shutil.make_archive(str(archive_path.with_suffix("")), "zip", root_dir=DIST,
                            base_dir=bundle.name)
    with ZipFile(archive_path) as package:
        entry = package.getinfo(exe.relative_to(DIST).as_posix())
        if sys.platform == "darwin" and not ((entry.external_attr >> 16) & 0o111):
            raise SystemExit("The macOS executable lost its permissions.")
        if package.testzip() is not None:
            raise SystemExit("Corrupt ZIP. Rebuild the companion.")
    return archive_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke-test", action="store_true", help="Check the frozen GUI offscreen")
    options = parser.parse_args()
    tag = target()
    BUILD.mkdir(parents=True, exist_ok=True)
    bundle, exe = freeze()
    if options.smoke_test:
        subprocess.run([exe, "--smoke-test"], cwd=BUILD, timeout=60, check=True,
                       env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
    output = archive(bundle, exe, tag)
    print("Application:", bundle if sys.platform == "darwin" else exe)
    print("Archive:", output)


if __name__ == "__main__":
    main()
