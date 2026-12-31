#ifndef WOKWI_DISPLAY_MOCK
#include "Provisioning.h"
#include "SetupBle.h"
#include "adapters/NeoMatrixDisplay.h"
#include "config/HardwareConfiguration.h"
#include "config/UserConfiguration.h"
#include <Preferences.h>
#include <WiFi.h>
#include <esp_wifi.h>
#include <esp_bt.h>

namespace provisioning
{
namespace
{
using namespace wall;
Settings active;
Preferences storage;
bool configured = false;
bool storageReady = false;
uint32_t lastAttempt;
// Reboot into setup to keep Bluedroid out of the normal rendering heap.
RTC_NOINIT_ATTR uint32_t setupRequest;
constexpr uint32_t SetupMagic = 0x46574254;

void message(NeoMatrixDisplay &display, const String &line)
{
    static String previous;
    if (previous != line)
    {
        display.displayMessage(line);
        previous = line;
    }
}

void restart(NeoMatrixDisplay &display, const char *line, uint32_t wait)
{
    display.displayMessage(line);
    delay(wait);
    ESP.restart();
}

bool save(const Settings &settings)
{
    if (!storageReady) return false;
    Bytes record;
    record.encode(settings);
    if (!record.size) return false;
    // One atomic NVS blob replaces the entire record, never individual fields.
    const bool saved = storage.putBytes("settings", record.data, record.size) == record.size;
    record.clear();
    return saved;
}

bool load()
{
    if (!storageReady || !storage.isKey("settings")) return false;
    Bytes record;
    record.size = storage.getBytes("settings", record.data, MaxBytes);
    Settings restored = active;
    const bool ok = record.decode(restored, true);
    if (ok)
    {
        active = restored;
        if (record.data[0] != Version) save(active);
    }
    wipe(&restored, sizeof(restored));
    record.clear();
    return ok;
}

bool connect(const Settings &s)
{
    lastAttempt = millis();
    // Avoid Arduino's persistent STA config and its automatic reconnection to
    // the previous AP during a trial. Starting STA fresh also clears old DHCP.
    if (WiFi.getMode() != WIFI_OFF && !WiFi.mode(WIFI_OFF)) return false;
    WiFi.persistent(false);
    WiFi.setAutoReconnect(false);
    if (!WiFi.mode(WIFI_STA) || esp_wifi_set_storage(WIFI_STORAGE_RAM) != ESP_OK)
        return false;
    return WiFi.begin(s.ssid, s.password) != WL_CONNECT_FAILED;
}

bool testWifi(const Settings &candidate)
{
    if (!connect(candidate)) return false;
    while (millis() - lastAttempt < 20000UL)
    {
        if (WiFi.status() == WL_CONNECTED && WiFi.localIP() != IPAddress(0, 0, 0, 0) &&
            WiFi.SSID() == candidate.ssid) return true;
        delay(100);
    }
    return false;
}

void runSetup(NeoMatrixDisplay &display)
{
    display.displayMessage("Starting BLE");
    if (!setupBle::start()) restart(display, "BLE error", 2500);
    uint32_t held = 0;
    bool released = false;
    while (setupBle::windowOpen())
    {
        if (digitalRead(HardwareConfiguration::SETUP_PIN) == HIGH)
        {
            released = true;
            held = 0;
        }
        else if (released)
        {
            if (!held) held = millis();
            if (millis() - held >= 10000UL)
            {
                const bool cleared = storageReady && storage.clear();
                while (digitalRead(HardwareConfiguration::SETUP_PIN) == LOW)
                {
                    message(display, cleared ? "Reset: release BOOT" : "NVS error: release");
                    delay(25);
                }
                restart(display, cleared ? "Settings cleared" : "Storage error", 1500);
            }
        }
        if (held)
        {
            message(display, "Hold 10s to erase");
            delay(25);
            continue;
        }
        Bytes request;
        if (setupBle::receive(request))
        {
            display.displayMessage("Checking settings");
            const char *result = applyPatch(active, request, testWifi, save);
            setupBle::finish(result);
            restart(display, result, 4000);
        }
        const char *line = setupBle::message();
        if (!strcmp(line, "ble_error") || !strcmp(line, "disconnected"))
            restart(display, "Retry: hold BOOT", 2000);
        message(display, !strcmp(line, "ready") ? "BLE: FlightWall" : line);
        delay(30);
    }
    display.displayMessage("Setup expired");
    while (digitalRead(HardwareConfiguration::SETUP_PIN) == LOW) delay(20);
    ESP.restart();
}
} // namespace

void begin(NeoMatrixDisplay &display)
{
    pinMode(HardwareConfiguration::SETUP_PIN, INPUT_PULLUP);
    storageReady = storage.begin("flightwall", false);
    active.brightness = constrain(UserConfiguration::DISPLAY_BRIGHTNESS, 1, 5);
    configured = load();
    display.setBrightness(active.brightness);
    const bool setupMode = esp_reset_reason() == ESP_RST_SW && setupRequest == SetupMagic;
    setupRequest = 0;
    if (setupMode) runSetup(display);
    // The normal boot never needs the BT controller. Reclaim RAM for the feed.
    esp_bt_controller_mem_release(ESP_BT_MODE_BTDM);
    if (!storageReady) display.displayMessage("NVS error: hold BOOT");
    else if (configured) connect(active);
    else display.displayMessage("Hold BOOT 2s for BLE");
}

bool update(NeoMatrixDisplay &display)
{
    static uint32_t down = 0;
    if (digitalRead(HardwareConfiguration::SETUP_PIN) == LOW)
    {
        if (!down) down = millis();
        if (millis() - down >= 2000UL)
        {
            display.displayMessage("Release BOOT for BLE");
            while (digitalRead(HardwareConfiguration::SETUP_PIN) == LOW) delay(20);
            setupRequest = SetupMagic;
            ESP.restart();
        }
        return true;
    }
    down = 0;
    if (!configured) return true;
    if (WiFi.status() != WL_CONNECTED && millis() - lastAttempt >= 20000UL)
        connect(active);
    return false;
}

const wall::Settings &current() { return active; }
} // namespace provisioning
#endif
