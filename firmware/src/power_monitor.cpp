#include <Arduino.h>
#include <driver/adc.h>
#include <esp_adc_cal.h>
#include "board.h"
#include "power_monitor.h"

static PowerTelemetry powerTelemetry{};
static portMUX_TYPE telemetryLock=portMUX_INITIALIZER_UNLOCKED;

PowerTelemetry readPowerTelemetry() {
  portENTER_CRITICAL(&telemetryLock);
  const auto copy=powerTelemetry;
  portEXIT_CRITICAL(&telemetryLock);
  return copy;
}

static void monitorTask(void*) {
  static_assert(Board::BatteryAdc==1 && Board::VbusAdc==2,"Update ADC1 channel mapping with board pins");
  // Both pads belong to ADC1, so Wi-Fi's ADC2 ownership cannot block them.
  constexpr auto atten=ADC_ATTEN_DB_6; // 0..1750mV: divider permits 0..7.05V.
  const bool configured=adc1_config_width(ADC_WIDTH_BIT_12)==ESP_OK &&
    adc1_config_channel_atten(ADC1_CHANNEL_0,atten)==ESP_OK &&
    adc1_config_channel_atten(ADC1_CHANNEL_1,atten)==ESP_OK;
  esp_adc_cal_characteristics_t calibration{};
  const bool calibrated=esp_adc_cal_check_efuse(ESP_ADC_CAL_VAL_EFUSE_TP_FIT)==ESP_OK;
  if (calibrated) esp_adc_cal_characterize(ADC_UNIT_1,atten,ADC_WIDTH_BIT_12,0,&calibration);
  // Divider Thevenin resistance is 248k: allow >6 RC constants at boot.
  vTaskDelay(pdMS_TO_TICKS(160));
  TickType_t tick=xTaskGetTickCount();
  uint32_t sequence=0;
  for (;;) {
    uint32_t bat=0,usb=0;
    bool valid=configured && calibrated;
    if (configured) for (unsigned i=0;i<8;++i) {
      const int b=adc1_get_raw(ADC1_CHANNEL_0),v=adc1_get_raw(ADC1_CHANNEL_1);
      if (b<0 || b>=4095 || v<0 || v>=4095) valid=false;
      bat+=b<0?0:unsigned(b);usb+=v<0?0:unsigned(v);
    }
    bat=(bat+4)/8;usb=(usb+4)/8;
    PowerTelemetry next{++sequence,millis(),bat,usb,0,0,calibrated,valid};
    if (valid) {
      next.batteryMv=supplyMillivolts(esp_adc_cal_raw_to_voltage(bat,&calibration));
      next.vbusMv=supplyMillivolts(esp_adc_cal_raw_to_voltage(usb,&calibration));
    }
    portENTER_CRITICAL(&telemetryLock);
    powerTelemetry=next;
    portEXIT_CRITICAL(&telemetryLock);
    // Below the priority-4 USB current policy and priority-2 keys. Never use
    // these readings as permission to raise USB current or override U4.
    vTaskDelayUntil(&tick,pdMS_TO_TICKS(250));
  }
}

void startPowerMonitor() {
  if (xTaskCreatePinnedToCore(monitorTask,"pager-adc",3072,nullptr,1,nullptr,1)!=pdPASS) abort();
}
