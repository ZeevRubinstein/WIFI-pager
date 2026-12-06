#pragma once
#include <Adafruit_ST7789.h>
#include "board.h"

class PagerDisplay final : public Adafruit_ST7789 {
public:
  using Adafruit_ST7789::Adafruit_ST7789;
  void sleepPanel() {
    digitalWrite(Board::Backlight,LOW);
    if (panelSleeping_) return;
    sendCommand(ST77XX_DISPOFF);
    sendCommand(ST77XX_SLPIN);
    // ST7789V 9.1.11/12: >=5 ms after either sleep command and >=120 ms
    // between SLPOUT and SLPIN. 150 ms also allows RTOS tick rounding.
    delay(150);
    panelSleeping_=true;
  }
  void wakePanel() {
    if (!panelSleeping_) return;
    sendCommand(ST77XX_SLPOUT);
    delay(150);
    sendCommand(ST77XX_DISPON);
    panelSleeping_=false;
    // The application redraws before finishFrame() enables the backlight.
  }
  void finishFrame() {
    if (!panelSleeping_) digitalWrite(Board::Backlight,HIGH);
  }
protected:
  // init() calls commonInit()->begin() before sending its command table.
  // The upstream default is 32 MHz; setting speed after init() is too late.
  void begin(uint32_t = 0) override {
    Adafruit_ST77xx::begin(Board::DisplaySpiHz);
  }
private:
  bool panelSleeping_=false;
};
