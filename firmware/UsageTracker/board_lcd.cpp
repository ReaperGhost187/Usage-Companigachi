#include "board_lcd.h"
#include <Arduino.h>
#include <Wire.h>
#include "driver/spi_master.h"
#include "esp_lcd_panel_ops.h"
#include "esp_lcd_panel_rgb.h"
#include "esp_idf_version.h"
#include "st7701_init.h"
// Give the DMA refill routine more margin without increasing panel traffic.
#define LCD_PCLK_HZ 16000000

#define PIN_I2C_SDA 15
#define PIN_I2C_SCL 7
#define PIN_LCD_SCK 2
#define PIN_LCD_MOSI 1
#define PIN_LCD_BL 6
#define TCA9554_ADDR 0x20
#define EXIO_LCD_RST 1
#define EXIO_TP_RST 2
#define EXIO_LCD_CS 3
#define EXIO_SD_CS 4
#define EXIO_BUZZER 8

static uint8_t exioOut = 0;
static void tcaWrite(uint8_t reg, uint8_t v) {
  Wire.beginTransmission(TCA9554_ADDR); Wire.write(reg); Wire.write(v); Wire.endTransmission();
}
void exio_set(uint8_t pin, bool level) {
  if (level) exioOut |= (1 << (pin - 1)); else exioOut &= ~(1 << (pin - 1));
  tcaWrite(0x01, exioOut);
}

static spi_device_handle_t spiDev;
static void st7701Send(uint8_t isData, uint8_t v) {
  spi_transaction_t t = {};
  t.cmd = isData; t.addr = v; t.length = 0;
  spi_device_polling_transmit(spiDev, &t);
}

static esp_lcd_panel_handle_t panel = nullptr;
static uint16_t* fbs[3];
static volatile uint32_t vsyncCount = 0;
static uint32_t freeAt[3] = {0, 0, 0};
static int frontIdx = 0, prevFront = 2, renderIdx = 1;

static bool IRAM_ATTR onVsync(esp_lcd_panel_handle_t, const esp_lcd_rgb_panel_event_data_t*, void*) {
  vsyncCount = vsyncCount + 1;
  return false;
}

bool lcd_begin() {
  Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL, 400000);
  delay(50);
  tcaWrite(0x03, 0x00);                 // all expander pins = outputs
  exioOut = 0;
  exio_set(EXIO_LCD_CS, 1); exio_set(EXIO_SD_CS, 1); exio_set(EXIO_TP_RST, 1); exio_set(EXIO_BUZZER, 0);
  // panel reset
  exio_set(EXIO_LCD_RST, 0); delay(10); exio_set(EXIO_LCD_RST, 1); delay(50);

  // 3-wire SPI (9-bit: 1 D/C bit + 8 data bits) for the ST7701 command interface
  spi_bus_config_t bus = {};
  bus.mosi_io_num = PIN_LCD_MOSI; bus.miso_io_num = -1; bus.sclk_io_num = PIN_LCD_SCK;
  bus.quadwp_io_num = -1; bus.quadhd_io_num = -1; bus.max_transfer_sz = 64;
  if (spi_bus_initialize(SPI2_HOST, &bus, SPI_DMA_CH_AUTO) != ESP_OK) return false;
  spi_device_interface_config_t dev = {};
  dev.command_bits = 1; dev.address_bits = 8; dev.mode = 0;
  dev.clock_speed_hz = 10 * 1000 * 1000; dev.spics_io_num = -1; dev.queue_size = 1;
  if (spi_bus_add_device(SPI2_HOST, &dev, &spiDev) != ESP_OK) return false;

  exio_set(EXIO_LCD_CS, 0); delay(10);
  for (const auto& c : ST7701_INIT) {
    st7701Send(0, c.cmd);
    for (int i = 0; i < c.len; i++) st7701Send(1, c.data[i]);
    if (c.delayMs) delay(c.delayMs);
  }
  exio_set(EXIO_LCD_CS, 1); delay(10);
  // release the SPI bus (GPIO1/2 are shared with the SD slot)
  spi_bus_remove_device(spiDev); spi_bus_free(SPI2_HOST);

  esp_lcd_rgb_panel_config_t cfg;
  memset(&cfg, 0, sizeof(cfg));
  cfg.clk_src = LCD_CLK_SRC_PLL240M;
  cfg.timings.pclk_hz = LCD_PCLK_HZ;
  cfg.timings.h_res = 480; cfg.timings.v_res = 480;
  cfg.timings.hsync_pulse_width = 8;  cfg.timings.hsync_back_porch = 10; cfg.timings.hsync_front_porch = 50;
  cfg.timings.vsync_pulse_width = 2;  cfg.timings.vsync_back_porch = 18; cfg.timings.vsync_front_porch = 8;
  cfg.timings.flags.pclk_active_neg = 0;
  cfg.data_width = 16;
  cfg.bits_per_pixel = 16;
#if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 3, 0)
  cfg.dma_burst_size = 64;
#else
  cfg.psram_trans_align = 64;
#endif
  cfg.num_fbs = 3;
  cfg.bounce_buffer_size_px = 20 * 480;
  cfg.hsync_gpio_num = 38; cfg.vsync_gpio_num = 39; cfg.de_gpio_num = 40; cfg.pclk_gpio_num = 41;
  cfg.disp_gpio_num = -1;
  const int data[16] = {5, 45, 48, 47, 21,  14, 13, 12, 11, 10, 9,  46, 3, 8, 18, 17};   // B0-4, G0-5, R0-4
  for (int i = 0; i < 16; i++) cfg.data_gpio_nums[i] = data[i];
  cfg.flags.fb_in_psram = 1;
  esp_err_t result = esp_lcd_new_rgb_panel(&cfg, &panel);
  if (result == ESP_ERR_NO_MEM) {
    cfg.bounce_buffer_size_px = 10 * 480;
    result = esp_lcd_new_rgb_panel(&cfg, &panel);
  }
  if (result != ESP_OK) return false;
  Serial.printf("Panel: %lu Hz, %u lines per buffer\n",(unsigned long)LCD_PCLK_HZ,
    (unsigned)(cfg.bounce_buffer_size_px / 480));
  esp_lcd_rgb_panel_event_callbacks_t cbs = {};
  cbs.on_vsync = onVsync;
  esp_lcd_rgb_panel_register_event_callbacks(panel, &cbs, nullptr);
  esp_lcd_panel_reset(panel);
  esp_lcd_panel_init(panel);
  void *a, *b, *c;
  esp_lcd_rgb_panel_get_frame_buffer(panel, 3, &a, &b, &c);
  fbs[0] = (uint16_t*)a; fbs[1] = (uint16_t*)b; fbs[2] = (uint16_t*)c;
  for (int i = 0; i < 3; i++) memset(fbs[i], 0, 480 * 480 * 2);

  ledcAttach(PIN_LCD_BL, 20000, 10);
  lcd_backlight(0);
  return true;
}

uint16_t* lcd_backbuffer() {
  // wait until the scanout has certainly moved off this buffer (2 vsyncs after it was replaced)
  uint32_t t0 = millis();
  while ((int32_t)(vsyncCount - freeAt[renderIdx]) < 0 && millis() - t0 < 60) vTaskDelay(1);
  if ((int32_t)(vsyncCount - freeAt[renderIdx]) < 0) return nullptr;
  return fbs[renderIdx];
}

bool lcd_present() {
  if (esp_lcd_panel_draw_bitmap(panel, 0, 0, 480, 480, fbs[renderIdx]) != ESP_OK) return false;
  freeAt[frontIdx] = vsyncCount + 2;
  prevFront = frontIdx;
  frontIdx = renderIdx;
  renderIdx = 3 - frontIdx - prevFront;
  return true;
}

void lcd_backlight(uint8_t pct) {
  if (pct > 100) pct = 100;
  ledcWrite(PIN_LCD_BL, (uint32_t)pct * 1023 / 100);
}
