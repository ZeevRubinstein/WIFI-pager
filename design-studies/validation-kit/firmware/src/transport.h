#pragma once
#include <Arduino.h>
#include <ArduinoJson.h>
#include "board.h"

enum class JobKind { Next, Frame, Reply };
struct Job { JobKind kind; char id[37]; int index; };
struct Result {
  Job job;
  int code;
  char id[37];
  int frames, choices;
};
enum class Link { Setup, NoNetworks, Joining, Clock, Ready };
void startNetwork(const JsonDocument& cfg);
void stopNetwork();
bool networkStopped();
Link connection();
int activeProfile();
bool startJob(const Job& item);
bool readResult(Result& r);
extern uint8_t incomingBitmap[Board::FrameBytes];
