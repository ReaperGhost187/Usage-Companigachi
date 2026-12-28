"""Reproduce firmware stills and the optional five-account movies from native C++.
Run from a VS x64 Developer Command Prompt, or with CXX=c++ on Linux/macOS.
This path never invokes upload, serial, a board programmer, or the hub.
"""
from pathlib import Path
import argparse
import os
import shutil
import subprocess as sp
import sys
from encode import tool

ROOT = Path(__file__).resolve().parents[1]
BUILD, TOOLS = ROOT / "build", ROOT / "tools"
FW = ROOT / "firmware" / "UsageTracker"
DOC = ROOT / "docs"


def build(name, source):
    compiler = os.environ.get("CXX", "cl" if os.name == "nt" else "c++")
    path = BUILD / (name + (".exe" if os.name == "nt" else ""))
    if Path(compiler).stem.lower() == "cl":
        if not shutil.which(compiler):
            raise SystemExit("Run inside a Visual Studio x64 Developer Command Prompt.")
        flags = ["/nologo", "/std:c++17", "/EHsc", "/O2", "/D_CRT_SECURE_NO_WARNINGS",
                 "/I" + str(FW), "/Fe:" + str(path)]
    else:
        flags = ["-std=c++17", "-O2", "-I", FW, "-o", path]
    sp.run([compiler, *flags, FW/"pulse.cpp", TOOLS/source], cwd=BUILD, check=True)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--movie", type=Path, help="also write the MP4 and HTML player into this directory")
    parser.add_argument("--five", type=Path, help="write the 20-second Gemini project reel to an MP4 file")
    parser.add_argument("--layouts", type=Path, help="show all five layouts and the account controls in a 26-second MP4")
    parser.add_argument("--bake", action="store_true", help="regenerate the deterministic texture header")
    options = parser.parse_args()
    BUILD.mkdir(exist_ok=True)
    DOC.mkdir(exist_ok=True)
    if options.bake:
        sp.run(["node", TOOLS/"atlas.cjs"], check=True)
        sp.run(["node", TOOLS/"moffy"/"bake.cjs"], check=True)
    sp.run([build("check", "check.cpp")], cwd=BUILD, check=True)
    preview = build("preview", "film.cpp")
    ffmpeg = tool("ffmpeg")
    for label, frame in (("overview", 0), ("detail", 113), ("gemini", 1080), ("companion", 1418)):
        raw = sp.check_output([preview, str(frame)])
        assert len(raw) == 480 * 480 * 2
        sp.run([ffmpeg, "-nostdin", "-y", "-v", "error", "-f", "rawvideo", "-video_size",
                "480x480", "-pixel_format", "rgb565le", "-i", "pipe:0", "-frames:v", "1",
                DOC/(label+".png")], check=True, input=raw)
    raw = sp.check_output([preview, "11", "settings"])
    sp.run([ffmpeg, "-nostdin", "-y", "-v", "error", "-f", "rawvideo", "-video_size",
            "480x480", "-pixel_format", "rgb565le", "-i", "pipe:0", "-frames:v", "1",
            DOC/"settings.png"], check=True, input=raw)
    if options.layouts:
        sp.run([sys.executable, TOOLS/"encode.py", options.layouts, "--fps", "10", "--frames", "260",
                "--", preview, "--layouts"], check=True)
    if options.movie:
        out = options.movie.resolve()
        out.mkdir(parents=True, exist_ok=True)
        film, cues = out/"Usage-Pulse.mp4", BUILD/"cues.json"
        cues.write_bytes(sp.check_output([preview, "--index"]))
        sp.run([sys.executable, TOOLS/"encode.py", film, "--frames", "1500", "--", preview], check=True)
        sp.run(["node", TOOLS/"player.cjs", film, out/"Usage-Pulse.html", cues], check=True)
    if options.five:
        sp.run([sys.executable, TOOLS/"encode.py", options.five, "--fps", "10", "--frames", "200",
                "--", preview, "--five"], check=True)


if __name__ == "__main__":
    main()
