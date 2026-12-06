#include <Arduino.h>
#include <USB.h>
#include <tusb.h>
#include <soc/gpio_reg.h>
#include <atomic>
#include "board.h"
#include "power_control.h"

#if ARDUINO_USB_MODE || ARDUINO_USB_CDC_ON_BOOT
#error Rev F requires manually started TinyUSB to configure power before enumeration
#endif

USBCDC PagerUSB;
static PowerPolicy policy;
static UsbSession session;
static ChargeMode applied=ChargeMode::Usb100;
static std::atomic<ChargeMode> observed{ChargeMode::Usb100};
static std::atomic<bool> started{false};
static portMUX_TYPE powerLock=portMUX_INITIALIZER_UNLOCKED;

bool usbPowerPresent() {return digitalRead(Board::PowerGood)==LOW;}
ChargeMode currentChargeMode() {return observed.load();}
const char* chargeModeName() {
  switch(currentChargeMode()) {
    case ChargeMode::ResistorLimit:return "limited-charge";
    case ChargeMode::Suspend:return "usb-suspend";
    default:return "usb-default";
  }
}

static void updatePower() {
  portENTER_CRITICAL(&powerLock);
  const bool active=started.load();
  const bool present=usbPowerPresent();
  PowerInputs in{present,digitalRead(Board::CcOut1)==HIGH,digitalRead(Board::CcOut2)==HIGH,
                 session.configured(present,active && tud_mounted()),active && tud_suspended()};
  const ChargeMode wanted=policy.step(in,millis());
  changeChargePins(applied,wanted,Board::ChargeEn1,Board::ChargeEn2,
    [](uint32_t mask){REG_WRITE(GPIO_OUT_W1TC_REG,mask);},
    [](uint32_t mask){REG_WRITE(GPIO_OUT_W1TS_REG,mask);});
  applied=wanted;observed.store(wanted);
  portEXIT_CRITICAL(&powerLock);
}

static void usbEvent(void*,esp_event_base_t,int32_t,void*) {
  // Runs on the priority-5 USB event task, independently of LCD and HTTP work.
  // Read the stack's current state so a delayed event cannot restore stale permission.
  updatePower();
}

static void powerTask(void*) {
  TickType_t tick=xTaskGetTickCount();
  bool attached=false;
  for (;;) {
    const bool present=usbPowerPresent();
    if (present && !started.load()) {
      if (USB.begin()) {started.store(true);attached=true;}
    } else if (started.load() && present!=attached) {
      if (present) tud_connect(); else tud_disconnect();
      attached=present;
    }
    updatePower();
    vTaskDelayUntil(&tick,pdMS_TO_TICKS(5));
  }
}

void startPowerControl() {
  static_assert(Board::ChargeEn1<32 && Board::ChargeEn2<32,"Both charger pins must share GPIO register bank");
  pinMode(Board::PowerGood,INPUT_PULLUP);
  pinMode(Board::Charging,INPUT_PULLUP);
  pinMode(Board::CcOut1,INPUT_PULLUP);pinMode(Board::CcOut2,INPUT_PULLUP);
  digitalWrite(Board::ChargeEn1,LOW);digitalWrite(Board::ChargeEn2,LOW);
  pinMode(Board::ChargeEn1,OUTPUT);pinMode(Board::ChargeEn2,OUTPUT);
  // Disable Arduino's automatic USB start in platformio.ini. Descriptor and
  // callbacks must be configured before the host can enumerate the device.
  if (!USB.usbPower(500) || !USB.usbAttributes(0) || !USB.productName("Wi-Fi Pager BENCH N8R8")) abort();
  USB.onEvent(usbEvent);
  PagerUSB.begin(115200);
  if (xTaskCreatePinnedToCore(powerTask,"pager-power",3072,nullptr,4,nullptr,1)!=pdPASS) abort();
}
