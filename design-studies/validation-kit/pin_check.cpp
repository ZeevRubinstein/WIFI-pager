#include "firmware/src/board.h"
#include <cassert>
#include <set>
int main() {
  using namespace Board;
  assert(Clock==39 && Mosi==40 && CcOut1==14 && CcOut2==21);
  assert(ChipSelect==9 && DataCommand==10 && Reset==11 && Backlight==5);
  assert(Keys[0]==18 && Keys[1]==17 && Keys[2]==16 && Keys[3]==15 && Back==15);
  assert(PowerGood==8 && Charging==7 && ChargeEn1==12 && ChargeEn2==13);
  assert(DisplaySpiHz==10000000UL && FrameBytes==9600);
  int pins[]={Clock,Mosi,ChipSelect,DataCommand,Reset,Backlight,Motor,ChargeEn1,ChargeEn2,
              Charging,PowerGood,CcOut1,CcOut2,BatteryAdc,VbusAdc,Keys[0],Keys[1],Keys[2],Keys[3]};
  std::set<int> unique,forbidden={0,3,19,20,26,27,28,29,30,31,32,33,34,35,36,37,38,43,44,45,46,48};
  for(int pin:pins) { assert(!forbidden.count(pin)); assert(unique.insert(pin).second); }
}
