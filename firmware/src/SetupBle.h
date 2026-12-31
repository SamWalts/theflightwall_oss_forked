#pragma once
#include "WallSettings.h"

namespace setupBle
{
bool windowOpen();
bool start();
bool receive(wall::Bytes &request);
void finish(const char *result);
const char *message();
} // namespace setupBle
