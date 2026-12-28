"""Encode 480 x 480 little-endian RGB565 frames as an offline H.264 MP4.

Run either:
  python tools/encode.py preview.mp4 --frames 900 -- build/preview.exe
  python tools/encode.py preview.mp4 --fps 30 --raw build/preview.rgb565

Use --frames to check the expected count, including when the renderer pipes its
output. The renderer should put any logs on stderr and use binary stdout.
"""
from argparse import ArgumentParser
from pathlib import Path
import json
import shutil
import subprocess as sp
import sys
import tempfile

FRAME_BYTES = 480 * 480 * 2


def tool(name, explicit=None, sibling=None):
    candidates = [
        explicit, sibling, shutil.which(name),
        Path(r"C:\Program Files\DownloadHelper CoApp") / (name + ".exe"),
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return Path(candidate)
    raise SystemExit(f"Supply --{name} pointing at a local {name} executable.")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--frames", type=int, help="expected number of frames")
    parser.add_argument("--raw", type=Path)
    parser.add_argument("--ffmpeg")
    parser.add_argument("--ffprobe")
    argv = sys.argv[1:]
    split = argv.index("--") if "--" in argv else len(argv)
    args = parser.parse_args(argv[:split])
    command = argv[split+1:]
    if bool(args.raw) == bool(command):
        parser.error("use --raw <file> or append -- <renderer> [arguments]")
    if args.fps < 1 or args.output.suffix.lower() != ".mp4":
        parser.error("use a positive frame rate and an .mp4 output file")
    ffmpeg = tool("ffmpeg", args.ffmpeg)
    ffprobe = tool("ffprobe", args.ffprobe, ffmpeg.with_name("ffprobe" + ffmpeg.suffix))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output.parent) as tmpdir:
        video = Path(tmpdir) / "preview.mp4"
        cmd = [
            ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-xerror",
            "-f", "rawvideo", "-pixel_format", "rgb565le", "-video_size", "480x480",
            "-framerate", str(args.fps), "-i", "pipe:0", "-an",
            "-vf", "scale=out_color_matrix=bt709:out_range=tv:flags=bicubic+accurate_rnd,format=yuv420p",
            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
            "-color_range", "tv", "-c:v", "libx264", "-preset", "medium", "-crf", "13",
            "-g", str(args.fps * 2), "-movflags", "+faststart", video,
        ]
        render = sp.Popen(command, stdout=sp.PIPE) if command else None
        count = 0
        try:
            with (render.stdout if render else args.raw.open("rb")) as src, sp.Popen(cmd, stdin=sp.PIPE) as enc:
                with enc.stdin:
                    while frame := src.read(FRAME_BYTES):
                        if len(frame) != FRAME_BYTES:
                            raise SystemExit(f"Partial frame after {count} full frames ({len(frame)} trailing bytes).")
                        enc.stdin.write(frame)
                        count += 1
            if enc.returncode:
                raise SystemExit(f"FFmpeg exited with code {enc.returncode}.")
            if render and render.wait():
                raise SystemExit(f"Renderer exited with code {render.returncode}.")
        finally:
            if render and render.poll() is None:
                render.kill()
                render.wait()
        if not count or (args.frames is not None and args.frames != count):
            raise SystemExit(f"Unexpected frame count {count} (requested {args.frames}).")
        meta = json.loads(sp.check_output([
            ffprobe, "-v", "error", "-count_frames", "-select_streams", "v:0",
            "-show_entries", "stream=codec_name,pix_fmt,width,height,nb_read_frames,avg_frame_rate",
            "-of", "json", video,
        ]))["streams"][0]
        if (meta["codec_name"], meta["pix_fmt"], meta["width"], meta["height"],
                int(meta["nb_read_frames"]), meta["avg_frame_rate"]) != (
                    "h264", "yuv420p", 480, 480, count, f"{args.fps}/1"):
            raise SystemExit(f"Failed MP4 verification: {meta}")
        video.replace(args.output)
        print(f"{args.output} verified with {count} frames at {args.fps} fps ({count / args.fps:.2f} s)")


if __name__ == "__main__":
    main()
