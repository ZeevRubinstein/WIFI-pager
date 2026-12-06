#pragma once
// Rev F physical pin assignments; validated against the exported KiCad netlist.
namespace Board {
constexpr int Clock=36, Mosi=35, ChipSelect=9, DataCommand=10, Reset=11;
constexpr int Backlight=5, Motor=6;
constexpr int ChargeEn1=12, ChargeEn2=13, Charging=7, PowerGood=8;
constexpr int CcOut1=37, CcOut2=38, BatteryAdc=1, VbusAdc=2;
// ST7789V requires a write clock cycle >=66 ns, including initialization.
constexpr unsigned long DisplaySpiHz=10000000UL;
constexpr int Keys[]={18,17,16,15};
constexpr int Back=Keys[3];
constexpr int FrameBytes=320*240/8;
}
