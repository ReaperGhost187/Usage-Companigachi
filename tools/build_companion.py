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
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from types import CodeType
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


def check_extracted(archive_path, exe):
    """Test the exact delivered archive in a fresh path, never a live profile."""
    with tempfile.TemporaryDirectory(prefix='Usage Pulse download ', dir=BUILD) as folder:
        destination = Path(folder).resolve()
        if sys.platform == 'darwin':
            subprocess.run(['/usr/bin/ditto', '-x', '-k', str(archive_path), str(destination)], check=True)
        else:
            with ZipFile(archive_path) as package:
                package.extractall(destination)
        extracted = destination / exe.relative_to(DIST)
        if not extracted.is_file():
            raise SystemExit('The extracted archive is missing its executable.')
        subprocess.run([extracted, '--smoke-test'], cwd=destination, timeout=60, check=True,
                       env={**os.environ, 'QT_QPA_PLATFORM': 'offscreen'})

def audit_embedded(exe):
    """Fail closed on personal home paths hidden inside frozen Python code.

    Report module names, never the matched private string itself. This is one
    release check, not a comprehensive secret scanner.
    """
    from PyInstaller.archive.readers import CArchiveReader

    homes = re.compile(r"(?i)(?:[a-z]:[\\/]users[\\/]|/(?:Users|home)/)([^/\\\s'\"]+)")
    allowed = {"runner", "runneradmin"}

    # CPython's official macOS universal2 builds retain a vendor build prefix
    # in this one module. Do not allow arbitrary paths for that account name,
    # nor any exemption for our own build host.
    vendor = re.compile(r"/Users/nad/build_macos_installer-v3\.13\.\d+/installer/variant/binaries/")

    def private_path(value, module):
        if isinstance(value, str):
            if module == "_sysconfigdata__darwin_darwin":
                value = vendor.sub("/opt/cpython-vendor/", value)
            return any(m.group(1).lower() not in allowed for m in homes.finditer(value))
        if isinstance(value, CodeType):
            return private_path(value.co_filename, module) or private_path(value.co_consts, module)
        if isinstance(value, (tuple, list, set, frozenset)):
            return any(private_path(item, module) for item in value)
        if isinstance(value, dict):
            return private_path(tuple(value.items()), module)
        return False

    outer = CArchiveReader(str(exe))
    archives = [name for name, entry in outer.toc.items() if entry[-1] == 'z']
    if not archives:
        raise SystemExit("No embedded Python archive found.")
    failures = []
    for name in archives:
        pyz = outer.open_embedded_archive(name)
        for module in pyz.toc:
            if private_path(pyz.extract(module), module):
                failures.append(module)
    if failures:
        raise SystemExit("Embedded non-CI home paths detected in: " + ", ".join(sorted(set(failures))))
    print("Embedded Python home-path audit passed.")


def installer(bundle, exe, tag, smoke):
    """Build the native installer without modifying a live local installation."""
    if sys.platform == "win32":
        candidates = [shutil.which("ISCC.exe"),
                      Path(os.environ.get("ProgramFiles(x86)", "")) / "Inno Setup 6/ISCC.exe"]
        compiler = next((str(p) for p in candidates if p and Path(p).is_file()), None)
        if not compiler:
            raise SystemExit("Inno Setup 6 compiler not found.")
        subprocess.run([compiler, str(ROOT / "installer/UsagePulse.iss")], check=True)
        output = DIST / f"Usage-Pulse-{tag}-Setup.exe"
    else:
        output = DIST / f"Usage-Pulse-{tag}.dmg"
        with tempfile.TemporaryDirectory(prefix="Usage Pulse DMG ", dir=BUILD) as folder:
            stage = Path(folder)
            subprocess.run(["/usr/bin/ditto", bundle, stage / bundle.name], check=True)
            (stage / "Applications").symlink_to("/Applications")
            subprocess.run(["/usr/bin/hdiutil", "create", "-ov", "-volname", NAME,
                            "-srcfolder", stage, "-format", "UDZO", output], check=True)
        subprocess.run(["/usr/bin/hdiutil", "verify", output], check=True)
        if smoke:
            with tempfile.TemporaryDirectory(prefix="Usage Pulse mount ", dir=BUILD) as folder:
                subprocess.run(["/usr/bin/hdiutil", "attach", "-readonly", "-nobrowse",
                                "-mountpoint", folder, output], check=True)
                try:
                    mounted = Path(folder) / exe.relative_to(DIST)
                    subprocess.run([mounted, "--smoke-test"], cwd=BUILD, timeout=60,
                                   check=True, env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
                finally:
                    subprocess.run(["/usr/bin/hdiutil", "detach", folder], check=True)
    if not output.is_file():
        raise SystemExit("Installer missing.")
    print("Installer:", output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke-test", action="store_true", help="Check the frozen GUI offscreen")
    parser.add_argument("--release-audit", action="store_true", help="Reject non-CI home paths in embedded code")
    parser.add_argument("--installer", action="store_true", help="Build native unsigned QA installer")
    options = parser.parse_args()
    tag = target()
    BUILD.mkdir(parents=True, exist_ok=True)
    bundle, exe = freeze()
    if options.release_audit:
        audit_embedded(exe)
    if options.smoke_test:
        subprocess.run([exe, "--smoke-test"], cwd=BUILD, timeout=60, check=True,
                       env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
    output = archive(bundle, exe, tag)
    if options.smoke_test:
        check_extracted(output, exe)
    if options.installer:
        installer(bundle, exe, tag, options.smoke_test)
    inventory = {d.metadata["Name"]: d.version for d in metadata.distributions()}
    (DIST / f"Usage-Pulse-{tag}-dependencies.json").write_text(json.dumps({
        "python": platform.python_version(), "target": tag,
        "build_dependencies": dict(sorted(inventory.items()))}, indent=2) + "\n", encoding="utf-8")
    print("Application:", bundle if sys.platform == "darwin" else exe)
    print("Archive:", output)


if __name__ == "__main__":
    main()
