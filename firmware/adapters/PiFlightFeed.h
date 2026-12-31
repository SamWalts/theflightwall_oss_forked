#pragma once
#include <vector>
#include "models/FlightInfo.h"

class PiFlightFeed
{
public:
    enum class Status { Unavailable, Stale, Ok };
    bool fetchFlights(std::vector<FlightInfo> &flights, const char *host, uint16_t port);
    Status status() const { return _status; }
private:
    Status _status = Status::Unavailable;
};
