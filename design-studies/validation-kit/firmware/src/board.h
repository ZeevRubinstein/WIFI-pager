#pragma once
// BENCH ONLY: Waveshare N8R8-M. Requires GPIO8-to-GND strap; no pager power hardware.
namespace Board {
constexpr int Clock=39, Mosi=40, ChipSelect=9, DataCommand=10, Reset=11;
constexpr int Backlight=5, Motor=6;
constexpr int ChargeEn1=12, ChargeEn2=13, Charging=7, PowerGood=8;
constexpr int CcOut1=14, CcOut2=21, BatteryAdc=1, VbusAdc=2;
// ST7789V requires a write clock cycle >=66 ns, including initialization.
constexpr unsigned long DisplaySpiHz=10000000UL;
constexpr int Keys[]={18,17,16,15};
constexpr int Back=Keys[3];
constexpr int FrameBytes=320*240/8;
}
