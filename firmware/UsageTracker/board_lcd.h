#pragma once
#include <stdint.h>
// Waveshare ESP32-S3-Touch-LCD-2.8C display bring-up (TCA9554 expander + ST7701 over 3-wire SPI
// + 16-bit RGB panel) with tear-free triple buffering in PSRAM.
bool      lcd_begin();
uint16_t* lcd_backbuffer();          // buffer you may draw into now
void      lcd_present();             // show it (switches at the next frame start)
void      lcd_backlight(uint8_t pct);
void      exio_set(uint8_t pin, bool level);   // pin 1..8
