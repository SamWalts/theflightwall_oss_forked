#pragma once

#include <stdint.h>
#include <ctype.h>
#include <initializer_list>
#include <stddef.h>
#include <string.h>

namespace wall
{
constexpr uint8_t Version = 1;
constexpr size_t MaxBytes = 240;
constexpr uint8_t Wifi = 1, Host = 2, Port = 4, Brightness = 8;
constexpr uint8_t All = Wifi | Host | Port | Brightness;

struct Settings
{
    char ssid[33] = {};
    char password[65] = {};
    char host[128] = "raspberrypi.local";
    uint16_t port = 8080;
    uint8_t brightness = 5;
};

inline void wipe(void *data, size_t n)
{
    volatile uint8_t *p = static_cast<volatile uint8_t *>(data);
    while (n--) *p++ = 0;
}

inline bool validHost(const char *host)
{
    // Only a bare IPv4 address or DNS name may enter the HTTP authority.
    size_t label = 0;
    bool numeric = true;
    for (const char *p = host; *p; ++p)
    {
        if (*p == '.')
        {
            if (!label || p[-1] == '-') return false;
            label = 0;
            continue;
        }
        if (*p < '0' || *p > '9')
        {
            numeric = false;
            if (!((*p >= 'a' && *p <= 'z') || (*p >= 'A' && *p <= 'Z') ||
                  (*p == '-' && label))) return false;
        }
        if (++label > 63) return false;
    }
    if (!label || host[strlen(host) - 1] == '-') return false;
    if (!numeric) return true;

    const char *p = host;
    for (int i = 0; i < 4; ++i)
    {
        unsigned value = 0;
        const char *start = p;
        while (*p >= '0' && *p <= '9')
        {
            value = value * 10 + (*p++ - '0');
            if (value > 255) return false;
        }
        if (p == start || (p - start > 1 && *start == '0')) return false;
        if (i == 3) return *p == 0;
        if (*p++ != '.') return false;
    }
    return false;
}

inline bool valid(const Settings &s)
{
    if (!memchr(s.ssid, 0, sizeof(s.ssid)) || !memchr(s.password, 0, sizeof(s.password)) ||
        !memchr(s.host, 0, sizeof(s.host))) return false;
    const size_t n = strlen(s.password);
    if (!s.ssid[0] || n < 8 || n > 64 || !s.port || !validHost(s.host) ||
        !s.brightness || s.brightness > 5) return false;
    for (const unsigned char *p = reinterpret_cast<const unsigned char *>(s.password); *p; ++p)
    {
        if (*p < 32 || *p > 126) return false;
        if (n == 64 && !isxdigit(*p)) return false;
    }
    return true;
}

// The wire patch and the complete NVS record share a length-prefixed encoding.
struct Bytes
{
    uint8_t data[MaxBytes] = {};
    size_t size = 0;

    void clear()
    {
        wipe(data, sizeof(data));
        size = 0;
    }

    bool takeString(size_t &pos, char *out, size_t capacity) const
    {
        if (pos >= size) return false;
        const size_t len = data[pos++];
        if (len >= capacity || len > size - pos || memchr(data + pos, 0, len)) return false;
        memset(out, 0, capacity);
        memcpy(out, data + pos, len);
        pos += len;
        return true;
    }

    bool decode(Settings &s, bool stored) const
    {
        if (size < 2 || size > MaxBytes) return false;
        const uint8_t flags = data[1];
        if (!flags || (flags & ~All)) return false;
        // Accept a network-only v0 record and keep the current display default.
        if (stored ? !((data[0] == Version && flags == All) ||
                       (data[0] == 0 && flags == (Wifi | Host | Port)))
                   : data[0] != Version) return false;

        size_t pos = 2;
        if ((flags & Wifi) && (!takeString(pos, s.ssid, sizeof(s.ssid)) ||
                               !takeString(pos, s.password, sizeof(s.password)))) return false;
        if ((flags & Host) && !takeString(pos, s.host, sizeof(s.host))) return false;
        if (flags & Port)
        {
            if (size - pos < 2) return false;
            s.port = (data[pos] << 8) | data[pos + 1];
            pos += 2;
        }
        if (flags & Brightness)
        {
            if (pos >= size) return false;
            s.brightness = data[pos++];
        }
        return pos == size && valid(s);
    }

    void encode(const Settings &s)
    {
        clear();
        if (!valid(s)) return;
        data[size++] = Version;
        data[size++] = All;
        for (const char *field : {s.ssid, s.password, s.host})
        {
            const size_t len = strlen(field);
            data[size++] = len;
            memcpy(data + size, field, len);
            size += len;
        }
        data[size++] = s.port >> 8;
        data[size++] = s.port & 255;
        data[size++] = s.brightness;
    }
};

// Wi-Fi changes and endpoint changes commit together. The Pi may be offline.
template <typename TryWifi, typename Save>
const char *applyPatch(const Settings &active, Bytes &request, TryWifi tryWifi, Save save)
{
    Settings candidate = active;
    const bool ok = request.decode(candidate, false);
    const bool changeWifi = ok && (request.data[1] & Wifi);
    request.clear();
    const char *result = "invalid";
    if (ok)
    {
        if (changeWifi && !tryWifi(candidate)) result = "wifi_failed";
        else result = save(candidate) ? "saved" : "storage_error";
    }
    wipe(&candidate, sizeof(candidate));
    return result;
}

// ATT writes fit the default MTU. A new connection always starts at sequence 0.
struct Transfer
{
    Bytes body;
    uint8_t next = 0;

    void reset()
    {
        body.clear();
        next = 0;
    }

    enum Result { More, Complete, Invalid };
    Result push(const uint8_t *packet, size_t len)
    {
        if (len < 3 || len > 20 || packet[0] != next || packet[1] > 1 ||
            len - 2 > MaxBytes - body.size)
        {
            reset();
            return Invalid;
        }
        memcpy(body.data + body.size, packet + 2, len - 2);
        body.size += len - 2;
        ++next;
        return packet[1] ? Complete : More;
    }
};
} // namespace wall
