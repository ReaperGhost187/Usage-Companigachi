#pragma once
#include <stdint.h>
struct RGlyph { uint32_t off; uint8_t w, h; int8_t xo, yo; uint8_t adv; };
struct RFont  { const uint8_t* bmp; const RGlyph* g; uint8_t first, last; uint8_t ascent, descent; };
