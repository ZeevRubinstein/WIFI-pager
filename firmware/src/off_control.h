#pragma once

// Called after GPIO and power-task setup, before LCD/network initialization.
bool resumeOffMode();
// Call only after the network stops and the display/motor are turned off.
void startOffMode();
// Returns true while paging is off. USB/source control remains active.
bool handleOffMode();
