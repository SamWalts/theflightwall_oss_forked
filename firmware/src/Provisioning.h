#pragma once

#include "WallSettings.h"

class NeoMatrixDisplay;

namespace provisioning
{
void begin(NeoMatrixDisplay &display);
// Returns true while setup owns the panel and the network.
bool update(NeoMatrixDisplay &display);
const wall::Settings &current();
} // namespace provisioning
