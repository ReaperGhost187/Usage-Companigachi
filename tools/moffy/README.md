# Moffy RGB preview

A 12-second demonstration using the Usage Pulse renderer and simulated readings. It uses the same Moffy artwork as the firmware and runs independently of the hub. The actor uses the existing RGB565 buffer, a 2,048-byte color table and precomputed materials. Only the upper part of the fur stays blue. A color cycle takes 12 seconds. The change to red above 85 percent applies to the gauge.

## Reproduce

From the UsageTracker folder on Windows in a Visual Studio x64 Developer Command Prompt, run the following commands. The supplied coat.h is ready to use. To change the strand or texture generator, run `node tools/moffy/bake.cjs` first.

```
cl /nologo /O2 /EHsc /std:c++17 /D_CRT_SECURE_NO_WARNINGS tools\moffy\demo.cpp
demo.exe --bench
python tools\encode.py Moffy-RGB.mp4 --fps 10 --frames 120 -- demo.exe
```

On Linux or macOS use `c++ -std=c++17 -O2 tools/moffy/demo.cpp -o demo` and replace demo.exe with ./demo. Encoding needs Python 3, FFmpeg and ffprobe. The desktop benchmark alternates the same animated scene with a fixed and a moving palette. It checks that the change stays within the actor's area at each sample. It does not measure the ESP32 frame rate. The display hardware and any live Gemini data source are outside this preview.
