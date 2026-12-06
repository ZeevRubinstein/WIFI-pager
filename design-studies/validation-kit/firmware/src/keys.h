#pragma once
#include <stdint.h>
enum class Gesture { None, Tap, Hold, Repeat };
struct KeyEvent {Gesture gesture; int key;};
class KeyReader {
  int raw_=-1,stable_=-1;
  bool blocked_=true,held_=false;
  uint32_t changed_=0,pressed_=0,repeat_=0;
public:
  KeyEvent sample(int raw,uint32_t now) {
    if (raw!=raw_) {raw_=raw;changed_=now;}
    if (now-changed_<30) return {Gesture::None,-1};
    if (stable_!=raw_) {
      int prev=stable_;stable_=raw_;
      if (stable_==-1) {
        bool tap=!blocked_&&!held_&&prev>=0&&prev<4;
        blocked_=false; held_=false;
        return {tap?Gesture::Tap:Gesture::None,prev};
      }
      if (prev!=-1 || stable_>=4) blocked_=true; // Chords and key rollover never submit.
      pressed_=now; repeat_=now; held_=false;
    }
    if (stable_==-1) blocked_=false;
    if (blocked_ || stable_<0 || stable_>=4) return {Gesture::None,-1};
    if (!held_ && now-pressed_>=850) {held_=true;repeat_=now;return {Gesture::Hold,stable_};}
    if (held_ && now-repeat_>=180) {repeat_=now;return {Gesture::Repeat,stable_};}
    return {Gesture::None,-1};
  }
};
