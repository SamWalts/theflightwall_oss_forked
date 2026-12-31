#include "WallSettings.h"
#include <cassert>
#include <cstdio>

using namespace wall;

static Settings sample()
{
    Settings s;
    memset(s.ssid, 'S', 32);
    memset(s.password, 'X', 63);
    return s;
}

static void validate()
{
    Settings s = sample();
    assert(valid(s));
    Settings malformed = s;
    memset(malformed.ssid, 'a', sizeof(malformed.ssid));
    Bytes rejected;
    rejected.encode(malformed);
    assert(!rejected.size && !valid(malformed));
    for (const char *host : {"", "-bad", "a-.local", "a..local", "a.", "http://pi", "pi:80",
                             "pi/", "pi@host", "pi?test", "0", "1.2.3", "1.2.3.4.5", "300.1.1.1",
                             "127.0.1.01", "a b", "x\r\ny"}) assert(!validHost(host));
    for (const char *host : {"pi", "raspberrypi.local", "192.168.1.50", "pi-2.home"})
        assert(validHost(host));
    s.port = 0;
    assert(!valid(s));
    s.port = 65535;
    s.brightness = 6;
    assert(!valid(s));
    s.brightness = 1;
    s.password[63] = 'X';
    assert(!valid(s));
    memset(s.password, 'a', 64);
    assert(valid(s));
    s.password[7] = 0;
    assert(!valid(s));
}

static void records()
{
    Settings initial = sample();
    initial.brightness = 3;
    Bytes record;
    record.encode(initial);
    Settings reboot;
    assert(record.decode(reboot, true));
    assert(!strcmp(reboot.ssid, initial.ssid) && !strcmp(reboot.password, initial.password));
    assert(reboot.port == initial.port && reboot.brightness == 3);
    const size_t length = record.size;
    for (size_t i = 0; i < length; ++i)
    {
        record.size = i;
        assert(!record.decode(reboot, true));
    }
    record.size = length;
    record.data[0] = 2;
    assert(!record.decode(reboot, true));
    record.data[0] = 0;
    record.data[1] = Wifi | Host | Port;
    --record.size;
    Settings migrated;
    assert(record.decode(migrated, true));
    assert(migrated.brightness == 5 && migrated.port == initial.port);
    record.encode(migrated);
    assert(record.data[0] == Version && record.data[1] == All);
    record.clear();
    for (auto b : record.data) assert(b == 0);
}

static void transactions()
{
    const Settings original = sample();
    Settings persisted = original;
    int tests = 0, writes = 0;
    bool wifiOk = false, storageOk = true;
    auto test = [&](const Settings &) { ++tests; return wifiOk; };
    auto save = [&](const Settings &s) {
        ++writes;
        if (storageOk) persisted = s;
        return storageOk;
    };
    Bytes request;
    Settings candidate = original;
    candidate.ssid[0] = 'T';
    candidate.port = 9123;
    request.encode(candidate);
    assert(!strcmp(applyPatch(original, request, test, save), "wifi_failed"));
    assert(!writes && tests == 1 && request.size == 0 && persisted.port == original.port);
    wifiOk = true;
    storageOk = false;
    request.encode(candidate);
    assert(!strcmp(applyPatch(original, request, test, save), "storage_error"));
    assert(writes == 1 && tests == 2 && persisted.ssid[0] == 'S');
    storageOk = true;
    request.encode(candidate);
    assert(!strcmp(applyPatch(original, request, test, save), "saved"));
    assert(writes == 2 && tests == 3 && persisted.ssid[0] == 'T' && persisted.port == 9123);

    // Endpoint-only changes preserve Wi-Fi even with the network down.
    wifiOk = false;
    request.data[0] = Version;
    request.data[1] = Port;
    request.data[2] = 1;
    request.data[3] = 0;
    request.size = 4;
    assert(!strcmp(applyPatch(original, request, test, save), "saved"));
    assert(writes == 3 && tests == 3 && persisted.port == 256 && persisted.ssid[0] == 'S');
    for (uint8_t flags : {0, 4, 16, 255})
    {
        request.size = 4;
        request.data[0] = Version;
        request.data[1] = flags;
        assert(!strcmp(applyPatch(original, request, test, save), "invalid"));
    }
    assert(writes == 3 && tests == 3);
}

static void fragments()
{
    Transfer t;
    uint8_t packet[21] = {};
    assert(t.push(packet, 2) == Transfer::Invalid);
    assert(t.push(packet, 21) == Transfer::Invalid);
    assert(t.push(packet, 20) == Transfer::More);
    assert(t.push(packet, 20) == Transfer::Invalid);
    assert(t.body.size == 0);
    for (int i = 0; i < 13; ++i)
    {
        packet[0] = i;
        assert(t.push(packet, 20) == Transfer::More);
    }
    packet[0] = 13;
    assert(t.push(packet, 20) == Transfer::Invalid);
    assert(t.body.size == 0 && t.next == 0);
}

int main(int argc, char **)
{
    validate();
    records();
    transactions();
    fragments();
    // Feed actual Python client frames into the firmware decoder.
    if (argc == 2)
    {
        Transfer transfer;
        int length;
        Settings active;
        unsigned count = 0;
        while ((length = getchar()) != EOF)
        {
            uint8_t packet[20];
            assert(length <= 20 && fread(packet, 1, length, stdin) == size_t(length));
            auto result = transfer.push(packet, length);
            assert(result != Transfer::Invalid);
            if (result == Transfer::Complete)
            {
                assert(transfer.body.decode(active, false));
                transfer.reset();
                ++count;
            }
        }
        assert(count == 2 && !transfer.body.size);
        assert(strlen(active.ssid) == 32 && strlen(active.password) == 63);
        assert(!strcmp(active.host, "wall.local") && active.port == 65535 && active.brightness == 2);
    }
}
