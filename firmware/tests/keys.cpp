#include "../src/keys.h"
#include <cassert>
#include <vector>
#include <cstdio>
struct Simulator {
  uint32_t t=0;
  KeyReader keys;
  std::vector<KeyEvent> events;
  void hold(int key,int ms) {
    for (int i=0;i<ms;i+=5,t+=5) {
      auto e=keys.sample(key,t);
      if (e.gesture!=Gesture::None) events.push_back(e);
    }
  }
};
int main() {
  Simulator s;
  s.hold(3,1300);s.hold(-1,50);
  assert(s.events.empty()); // Boot or deep-sleep wake while Back is down.
  s.hold(2,5);s.hold(-1,15);s.hold(2,70);s.hold(-1,40);
  assert(s.events.size()==1 && s.events.back().gesture==Gesture::Tap && s.events.back().key==2);
  s.events.clear();
  s.hold(2,65);s.hold(4,60);s.hold(3,80);s.hold(-1,60);
  assert(s.events.empty()); // No inadvertent approval from two keys or rollover.
  s.hold(3,1200);s.hold(-1,60);
  assert(s.events[0].gesture==Gesture::Hold && s.events[0].key==3);
  for (auto e:s.events) assert(e.gesture!=Gesture::Tap);
  s.events.clear();s.t=UINT32_MAX-125;
  s.hold(-1,60);s.hold(0,100);s.hold(-1,60);
  assert(s.events.size()==1 && s.events[0].gesture==Gesture::Tap);
  puts("PASS key bounce, short tap, chords, hold/release, boot wake suppression, timer rollover");
}
