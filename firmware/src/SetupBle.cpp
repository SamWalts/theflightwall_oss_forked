#ifndef WOKWI_DISPLAY_MOCK
#include "SetupBle.h"
#include <Arduino.h>
#include <esp32-hal-bt.h>
#include <esp_bt_main.h>
#include <esp_gap_ble_api.h>
#include <esp_gatts_api.h>
#include <atomic>

namespace setupBle
{
namespace
{
// UUIDs in ATT byte order. Command is write-only and status is read-only.
uint8_t service[] = {0x01,0x80,0x12,0xfa,0x94,0x45,0x8c,0x91,0xb8,0x47,0x2e,0x35,0x00,0x00,0x8a,0x47};
uint8_t command[16], status[16];
uint16_t primary = ESP_GATT_UUID_PRI_SERVICE, declaration = ESP_GATT_UUID_CHAR_DECLARE;
uint8_t writeProp = ESP_GATT_CHAR_PROP_BIT_WRITE, readProp = ESP_GATT_CHAR_PROP_BIT_READ;
enum Attribute { Service, WriteDeclaration, Command, ReadDeclaration, Status, Count };
esp_gatts_attr_db_t attributes[Count] = {
    {{ESP_GATT_AUTO_RSP}, {2, (uint8_t *)&primary, ESP_GATT_PERM_READ, 16, 16, service}},
    {{ESP_GATT_AUTO_RSP}, {2, (uint8_t *)&declaration, ESP_GATT_PERM_READ, 1, 1, &writeProp}},
    {{ESP_GATT_RSP_BY_APP}, {16, command, ESP_GATT_PERM_WRITE_ENC_MITM, 20, 0, nullptr}},
    {{ESP_GATT_AUTO_RSP}, {2, (uint8_t *)&declaration, ESP_GATT_PERM_READ, 1, 1, &readProp}},
    {{ESP_GATT_RSP_BY_APP}, {16, status, ESP_GATT_PERM_READ_ENC_MITM, 20, 0, nullptr}}
};

uint16_t handles[Count];
uint8_t advertisement[] = {2, 0x01, 0x06, 11, 0x09, 'F','l','i','g','h','t','W','a','l','l'};
esp_ble_adv_params_t advertising = {
    0x40, 0x80, ADV_TYPE_IND, BLE_ADDR_TYPE_PUBLIC, {}, BLE_ADDR_TYPE_PUBLIC,
    ADV_CHNL_ALL, ADV_FILTER_ALLOW_SCAN_ANY_CON_ANY
};

// Bluetooth callbacks run on the BT task. Hand one complete request to loop()
// and publish only a short, non-sensitive result in the opposite direction.
wall::Transfer transfer;
std::atomic<const char *> state{"starting"};
std::atomic<int> pin{-1};
std::atomic<bool> pending{false};
std::atomic<bool> submitted{false};
std::atomic<bool> authenticated{false};
bool passkeyShown = false;
uint32_t opened;
esp_bd_addr_t peer;
bool connected = false;
uint16_t connectionId;

void fail()
{
    state.store("ble_error");
}

void gap(esp_gap_ble_cb_event_t event, esp_ble_gap_cb_param_t *p)
{
    switch (event)
    {
    case ESP_GAP_BLE_ADV_DATA_RAW_SET_COMPLETE_EVT:
        if (p->adv_data_raw_cmpl.status != ESP_BT_STATUS_SUCCESS || !windowOpen() ||
            esp_ble_gap_start_advertising(&advertising) != ESP_OK) fail();
        break;
    case ESP_GAP_BLE_ADV_START_COMPLETE_EVT:
        state.store(p->adv_start_cmpl.status == ESP_BT_STATUS_SUCCESS ? "ready" : "ble_error");
        break;
    case ESP_GAP_BLE_SEC_REQ_EVT:
        esp_ble_gap_security_rsp(p->ble_security.ble_req.bd_addr, windowOpen() && connected &&
            !memcmp(peer, p->ble_security.ble_req.bd_addr, sizeof(peer)));
        break;
    case ESP_GAP_BLE_PASSKEY_NOTIF_EVT:
        if (connected && !memcmp(peer, p->ble_security.key_notif.bd_addr, sizeof(peer)))
        {
            passkeyShown = true;
            pin.store(p->ble_security.key_notif.passkey);
        }
        break;
    case ESP_GAP_BLE_NC_REQ_EVT:
        esp_ble_confirm_reply(p->ble_security.key_notif.bd_addr, false);
        break;
    case ESP_GAP_BLE_AUTH_CMPL_EVT:
    {
        const auto &auth = p->ble_security.auth_cmpl;
        pin.store(-1);
        const bool secure = connected && windowOpen() && passkeyShown && auth.success &&
                      !memcmp(peer, auth.bd_addr, sizeof(peer)) &&
                      (auth.auth_mode & ESP_LE_AUTH_REQ_SC_MITM) == ESP_LE_AUTH_REQ_SC_MITM;
        authenticated.store(secure);
        if (!secure) fail();
        else state.store("ready");
        break;
    }
    default:
        break;
    }
}

esp_gatt_status_t accept(const esp_ble_gatts_cb_param_t::gatts_write_evt_param &w)
{
    if (!authenticated.load() || !windowOpen() || w.conn_id != connectionId)
        return ESP_GATT_INSUF_AUTHENTICATION;
    if (w.handle != handles[Command] || !w.need_rsp || w.is_prep || w.offset)
        return ESP_GATT_REQ_NOT_SUPPORTED;
    if (submitted.load()) return ESP_GATT_BUSY;
    const auto result = transfer.push(w.value, w.len);
    if (result == wall::Transfer::Invalid) return ESP_GATT_INVALID_ATTR_LEN;
    if (result == wall::Transfer::Complete)
    {
        submitted.store(true);
        state.store("checking");
        pending.store(true);
    }
    return ESP_GATT_OK;
}

void gatts(esp_gatts_cb_event_t event, esp_gatt_if_t iface, esp_ble_gatts_cb_param_t *p)
{
    switch (event)
    {
    case ESP_GATTS_REG_EVT:
        if (p->reg.status != ESP_GATT_OK ||
            esp_ble_gatts_create_attr_tab(attributes, iface, Count, 0) != ESP_OK) fail();
        break;
    case ESP_GATTS_CREAT_ATTR_TAB_EVT:
        if (p->add_attr_tab.status != ESP_GATT_OK || p->add_attr_tab.num_handle != Count)
        {
            fail();
            break;
        }
        memcpy(handles, p->add_attr_tab.handles, sizeof(handles));
        if (esp_ble_gatts_start_service(handles[Service]) != ESP_OK) fail();
        break;
    case ESP_GATTS_START_EVT:
        if (p->start.status != ESP_GATT_OK ||
            esp_ble_gap_config_adv_data_raw(advertisement, sizeof(advertisement)) != ESP_OK) fail();
        break;
    case ESP_GATTS_CONNECT_EVT:
        if (connected || submitted.load() || !windowOpen())
        {
            esp_ble_gap_disconnect(p->connect.remote_bda);
            break;
        }
        connected = true;
        passkeyShown = false;
        connectionId = p->connect.conn_id;
        memcpy(peer, p->connect.remote_bda, sizeof(peer));
        if (esp_ble_set_encryption(peer, ESP_BLE_SEC_ENCRYPT_MITM) != ESP_OK) fail();
        break;
    case ESP_GATTS_DISCONNECT_EVT:
        if (memcmp(peer, p->disconnect.remote_bda, sizeof(peer))) break;
        authenticated.store(false);
        connected = false;
        passkeyShown = false;
        pin.store(-1);
        if (!submitted.load())
        {
            transfer.reset();
            state.store("disconnected");
        }
        break;
    case ESP_GATTS_EXEC_WRITE_EVT:
        esp_ble_gatts_send_response(iface, p->exec_write.conn_id, p->exec_write.trans_id,
                                    ESP_GATT_REQ_NOT_SUPPORTED, nullptr);
        break;
    case ESP_GATTS_WRITE_EVT:
    {
        const auto &w = p->write;
        const auto result = accept(w);
        if (w.value && w.len) wall::wipe(w.value, w.len);
        if (w.need_rsp) esp_ble_gatts_send_response(iface, w.conn_id, w.trans_id, result, nullptr);
        break;
    }
    case ESP_GATTS_READ_EVT:
    {
        const auto &r = p->read;
        esp_gatt_rsp_t response = {};
        response.attr_value.handle = r.handle;
        esp_gatt_status_t result = ESP_GATT_OK;
        // A Wi-Fi trial accepted just before expiry can finish after the window.
        // Keep its result readable by the same peer until the scheduled restart.
        if (!authenticated.load() || r.conn_id != connectionId || (!windowOpen() && !submitted.load()))
            result = ESP_GATT_INSUF_AUTHENTICATION;
        else if (r.handle != handles[Status] || r.offset) result = ESP_GATT_INVALID_OFFSET;
        else
        {
            const char *value = state.load();
            response.attr_value.len = strlen(value);
            memcpy(response.attr_value.value, value, response.attr_value.len);
        }
        esp_ble_gatts_send_response(iface, r.conn_id, r.trans_id, result, &response);
        break;
    }
    default:
        break;
    }
}
} // namespace

bool windowOpen()
{
    return millis() - opened < 120000UL;
}

bool start()
{
    opened = millis();
    memcpy(command, service, 16);
    memcpy(status, service, 16);
    command[12] = 1;
    status[12] = 2;
    if (!btStart() || esp_bluedroid_init() != ESP_OK || esp_bluedroid_enable() != ESP_OK)
        return false;

    uint8_t auth = ESP_LE_AUTH_REQ_SC_MITM; // New passkey each session, no bonding.
    uint8_t io = ESP_IO_CAP_OUT;
    uint8_t strict = ESP_BLE_ONLY_ACCEPT_SPECIFIED_AUTH_ENABLE;
    uint8_t keySize = 16;
    return esp_ble_gap_register_callback(gap) == ESP_OK &&
           esp_ble_gatts_register_callback(gatts) == ESP_OK &&
           esp_ble_gap_set_security_param(ESP_BLE_SM_AUTHEN_REQ_MODE, &auth, 1) == ESP_OK &&
           esp_ble_gap_set_security_param(ESP_BLE_SM_IOCAP_MODE, &io, 1) == ESP_OK &&
           esp_ble_gap_set_security_param(ESP_BLE_SM_ONLY_ACCEPT_SPECIFIED_SEC_AUTH, &strict, 1) == ESP_OK &&
           esp_ble_gap_set_security_param(ESP_BLE_SM_MIN_KEY_SIZE, &keySize, 1) == ESP_OK &&
           esp_ble_gap_set_security_param(ESP_BLE_SM_MAX_KEY_SIZE, &keySize, 1) == ESP_OK &&
           esp_ble_gap_set_device_name("FlightWall") == ESP_OK &&
           esp_ble_gatts_app_register(0) == ESP_OK;
}

bool receive(wall::Bytes &request)
{
    if (!pending.exchange(false)) return false;
    request = transfer.body;
    transfer.reset();
    return true;
}

void finish(const char *result)
{
    state.store(result);
}

const char *message()
{
    static char line[25];
    const int code = pin.load();
    if (code >= 0)
    {
        snprintf(line, sizeof(line), "BLE PIN %06d", code);
        return line;
    }
    return state.load();
}
} // namespace setupBle
#endif
