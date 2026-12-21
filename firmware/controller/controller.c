#include "controller.h"
#include "../shared/spi_protocol.h"

#include <string.h>

/* Vendor application collection; one unnumbered 64-byte IN and OUT report. */
const uint8_t kvm_controller_report_descriptor[] = {
    0x06, 0x00, 0xff, 0x09, 0x01, 0xa1, 0x01, 0x15, 0x00, 0x26, 0xff, 0x00,
    0x75, 0x08, 0x95, KVM_CTRL_SIZE, 0x09, 0x02, 0x81, 0x02,
    0x09, 0x03, 0x91, 0x02, 0xc0
};
const size_t kvm_controller_report_descriptor_size = sizeof kvm_controller_report_descriptor;

static bool all_zero(const uint8_t *p, size_t n)
{
    for (size_t i = 0; i < n; ++i)
        if (p[i]) return false;
    return true;
}

/* A transaction returns the response that was armed BEFORE its CS falling
 * edge. Never interpret the simultaneous response as an ACK for a new write. */
static bool poll_ack(kvm_controller_t *c, uint8_t *ack, bool match_input)
{
    uint8_t poll[KVM_SPI_SIZE];
    kvm_spi_pack(poll, KVM_SPI_REQ, 0, KVM_SPI_POLL, NULL);
    return c->io.spi(c->io.ctx, poll, ack) &&
           kvm_spi_valid(ack, KVM_SPI_SIZE, KVM_SPI_ACK) &&
           (!match_input || all_zero(ack + 3, KVM_SPI_PAYLOAD)) &&
           (ack[2] <= KVM_SPI_INVALID || ack[2] == KVM_SPI_NO_ACK);
}

static uint8_t forward(kvm_controller_t *c, uint8_t op, const uint8_t *payload)
{
    if (!c->io.spi || !c->io.delay_us) return KVM_CTRL_UNSUPPORTED;
    uint8_t ack[KVM_SPI_SIZE], tx[KVM_SPI_SIZE];
    /* The previous reply may carry MSC data. At this stage we only
     * reserve a different sequence; require empty payload for the new ACK. */
    unsigned probe;
    for (probe = 0; probe < 3; ++probe) {
        if (poll_ack(c, ack, false)) break;
        c->io.delay_us(c->io.ctx, 1000);
    }
    if (probe == 3) return KVM_CTRL_SPI_UNKNOWN;
    /* A reset peer has lost its held-input state. Do not reassert a stale
     * button on a different target. Only RELEASE may resynchronize it. */
    if (op != KVM_SPI_RELEASE && ack[2] == KVM_SPI_NO_ACK) return KVM_CTRL_SPI_UNKNOWN;
    if (c->next_seq == ack[1]) ++c->next_seq;
    uint8_t seq = c->next_seq++;
    kvm_spi_pack(tx, KVM_SPI_REQ, seq, op, payload);

    for (unsigned attempt = 0; attempt < 4; ++attempt) {
        /* Even a failed transfer may already have reached the peer. Poll,
         * never blindly replay a non-idempotent relative mouse movement. */
        (void)c->io.spi(c->io.ctx, tx, ack);
        unsigned i;
        for (i = 0; i < 4; ++i) {
            c->io.delay_us(c->io.ctx, 1000);
            if (!poll_ack(c, ack, true) || ack[1] != seq || ack[2] == KVM_SPI_NO_ACK)
                continue;
            if (ack[2] == KVM_SPI_OK) return KVM_CTRL_OK;
            if (ack[2] == KVM_SPI_INVALID) return KVM_CTRL_HID_REJECTED;
            break; /* matching BUSY explicitly indicates not accepted */
        }
        if (i == 4) return KVM_CTRL_SPI_UNKNOWN;
    }
    return KVM_CTRL_BUSY;
}

static bool holding(const kvm_controller_t *c)
{
    return c->buttons != 0 || !all_zero(c->keyboard, sizeof c->keyboard);
}

static void forget_inputs(kvm_controller_t *c)
{
    memset(c->keyboard, 0, sizeof c->keyboard);
    c->buttons = 0;
    c->abs_mouse = false;
    c->release_pending = true;
}

static uint8_t release_inputs(kvm_controller_t *c, uint32_t now)
{
    forget_inputs(c);
    c->last_release_ms = now;
    uint8_t status = forward(c, KVM_SPI_RELEASE, NULL);
    c->release_pending = c->sync_needed = status != KVM_CTRL_OK;
    return status;
}

static bool valid_keyboard(const uint8_t *p)
{
    if (p[1]) return false;
    for (unsigned i = 2; i < 8; ++i) {
        if (!p[i]) continue;
        if (p[i] < 4 || p[i] > 0x65) return false;
        for (unsigned j = 2; j < i; ++j)
            if (p[j] == p[i]) return false;
    }
    return true;
}

static uint8_t input(kvm_controller_t *c, uint8_t op, const uint8_t *p, uint32_t now)
{
    if (c->io.switch_carries_hid && (c->route != 1 && c->route != 2))
        return KVM_CTRL_BUSY;
    if (c->sync_needed || c->release_pending) {
        uint8_t status = release_inputs(c, now);
        if (status != KVM_CTRL_OK) return status;
    }
    if (c->buttons && (op == KVM_SPI_MOUSE || op == KVM_SPI_MOUSE_ABS) &&
        c->abs_mouse != (op == KVM_SPI_MOUSE_ABS)) return KVM_CTRL_BUSY;
    uint8_t data[KVM_SPI_PAYLOAD] = {0};
    if (p) memcpy(data, p, op == KVM_SPI_KEYBOARD ? 8 : op == KVM_SPI_MOUSE_ABS ? 6 : 4);
    uint8_t status = forward(c, op, data);
    if (status == KVM_CTRL_OK) {
        if (op == KVM_SPI_KEYBOARD) memcpy(c->keyboard, data, 8);
        else if (op != KVM_SPI_KEEPALIVE) {
            c->buttons = data[0];
            c->abs_mouse = op == KVM_SPI_MOUSE_ABS;
        }
        c->last_input_ms = now;
    } else if (status == KVM_CTRL_SPI_UNKNOWN) {
        /* Do not regenerate potentially stale key/button state on a heartbeat. */
        forget_inputs(c);
        c->last_release_ms = now - 100u;
    }
    return status;
}

static uint8_t heartbeat(kvm_controller_t *c, uint32_t now)
{
    if (!holding(c)) return KVM_CTRL_OK;
    /* The peer renews its inactivity timer only on a fresh input report.
     * A stationary mouse update is sufficient; never repeat movement. */
    if (c->abs_mouse) return input(c, KVM_SPI_KEEPALIVE, NULL, now);
    const uint8_t stationary[] = { c->buttons, 0, 0, 0 };
    return input(c, KVM_SPI_MOUSE, stationary, now);
}

static bool isolate(kvm_controller_t *c)
{
    bool ok = c->io.oe && c->io.oe(c->io.ctx, true);
    c->route = ok ? 0 : KVM_CTRL_ROUTE_UNKNOWN;
    return ok;
}

void kvm_controller_route_lost(kvm_controller_t *c)
{
    (void)isolate(c);
    /* Preserve duplicate suppression. Replaying a stale success after a fault
     * would claim that the channel was still connected. */
    if (c->cached) {
        c->last_reply[6] = c->route;
        if (c->last_request[2] == KVM_CTRL_SWITCH && c->last_request[4] &&
            c->last_reply[2] == KVM_CTRL_OK)
            c->last_reply[2] = KVM_CTRL_SWITCH_ERROR;
        c->last_reply[63] = kvm_spi_crc8(c->last_reply, 63);
    }
}

static uint8_t route_to(kvm_controller_t *c, uint8_t route, uint32_t now)
{
    if (!c->io.oe || (route && (!c->io.select || !c->io.delay_us)))
        return KVM_CTRL_UNSUPPORTED;
    if (route == c->route) return KVM_CTRL_OK;
    uint8_t released = KVM_CTRL_OK;
    if (c->io.switch_carries_hid) {
        if (c->route && (holding(c) || c->release_pending))
            released = release_inputs(c, now);
        c->sync_needed = true;
    }
    if (!isolate(c)) return KVM_CTRL_SWITCH_ERROR;
    if (!route || released != KVM_CTRL_OK) return released;
    /* Disconnect first. This is a settling policy, not an enumeration check. */
    c->io.delay_us(c->io.ctx, 20000);
    if (!c->io.select(c->io.ctx, route == 2)) return KVM_CTRL_SWITCH_ERROR;
    c->io.delay_us(c->io.ctx, 10);
    if (!c->io.oe(c->io.ctx, false)) {
        (void)isolate(c);
        return KVM_CTRL_SWITCH_ERROR;
    }
    c->route = route;
    return KVM_CTRL_OK;
}

static bool oled_write(kvm_controller_t *c, const uint8_t *bytes, size_t n)
{
    if (c->io.i2c(c->io.ctx, c->io.oled_addr, bytes, n)) return true;
    c->oled_ready = c->display_on = false; /* state unknown until reinit */
    return false;
}

/* SSD1306 page mode. Each chunk explicitly sets page and start column. */
static bool oled_chunk(kvm_controller_t *c, uint8_t page, uint8_t col,
                       const uint8_t *pixels, size_t n)
{
    const uint8_t pos[] = {0, (uint8_t)(0xb0 | page), (uint8_t)(col & 15),
                           (uint8_t)(0x10 | (col >> 4))};
    uint8_t data[1 + KVM_CTRL_DATA - 2] = {0x40};
    if (pixels) memcpy(data + 1, pixels, n);
    return oled_write(c, pos, sizeof pos) && oled_write(c, data, n + 1);
}

static bool oled_display(kvm_controller_t *c, bool on)
{
    const uint8_t cmd[] = {0, on ? 0xaf : 0xae};
    if (!oled_write(c, cmd, sizeof cmd)) return false;
    c->display_on = on;
    return true;
}

static bool oled_init(kvm_controller_t *c)
{
    /* 128x32 module with internal charge pump and sequential COM pins.
     * The adapter must finish power stabilization/reset before this call. */
    static const uint8_t setup[] = {
        0, 0xae, 0xd5, 0x80, 0xa8, 0x1f, 0xd3, 0x00, 0x40, 0x8d, 0x14,
        0x20, 0x02, 0xa1, 0xc8, 0xda, 0x02, 0x81, 0x7f, 0xd9, 0xf1,
        0xdb, 0x20, 0xa4, 0xa6, 0x2e
    };
    c->oled_ready = c->display_on = false;
    if (!oled_write(c, setup, sizeof setup)) return false;
    for (uint8_t page = 0; page < 4; ++page)
        for (unsigned col = 0; col < 128; col += 32)
            if (!oled_chunk(c, page, (uint8_t)col, NULL, 32)) return false;
    if (!oled_display(c, true)) return false;
    c->oled_ready = true;
    return true;
}

/* Called outside the HID dispatcher. Only a host OLED report renews the
 * lease, not generic status queries or MSC traffic. */
void kvm_controller_oled_idle(kvm_controller_t *c, uint32_t now)
{
    static const uint8_t message[] = {
        0x46,0x49,0x49,0x49,0x31,0, /* S */
        0x7f,0x49,0x49,0x49,0x41,0, /* E */
        0x7f,0x09,0x19,0x29,0x46,0, /* R */
        0x1f,0x20,0x40,0x20,0x1f,0, /* V */
        0x7f,0x49,0x49,0x49,0x41,0,
        0x7f,0x09,0x19,0x29,0x46,0,
        0,0,0,0,0,0,
        0x3e,0x41,0x41,0x41,0x3e,0, /* O */
        0x7f,0x09,0x09,0x09,0x01,0, /* F */
        0x7f,0x09,0x09,0x09,0x01,0,
        0x7f,0x40,0x40,0x40,0x40,0, /* L */
        0x00,0x41,0x7f,0x41,0x00,0, /* I */
        0x7f,0x02,0x04,0x08,0x7f,0, /* N */
        0x7f,0x49,0x49,0x49,0x41      /* E */
    };
    if (!c->io.i2c || (c->io.oled_addr != 0x3c && c->io.oled_addr != 0x3d) ||
        c->oled_offline || c->oled_user_off ||
        now - c->oled_attempt_ms < 500u ||
        (c->oled_seen && now - c->oled_last_ms < KVM_CTRL_OLED_TIMEOUT_MS))
        return;
    c->oled_attempt_ms = now;
    /* Clear stale IP/metrics and show the local fallback in the center. */
    if (oled_init(c) &&
        oled_chunk(c, 1, 22, message, 48) &&
        oled_chunk(c, 1, 70, message + 48, sizeof message - 48))
        c->oled_offline = true;
}

static uint8_t execute(kvm_controller_t *c, const uint8_t *req, uint32_t now)
{
    const uint8_t op = req[2], n = req[3], *p = req + 4;
    switch (op) {
    case KVM_CTRL_STATUS:
        return n ? KVM_CTRL_INVALID : heartbeat(c, now);
    case KVM_CTRL_KEYBOARD:
        if (n != 8 || !valid_keyboard(p)) return KVM_CTRL_INVALID;
        return input(c, KVM_SPI_KEYBOARD, p, now);
    case KVM_CTRL_MOUSE:
        if (n != 4 || p[0] > 7 || p[1] == 128 || p[2] == 128 || p[3] == 128)
            return KVM_CTRL_INVALID;
        return input(c, KVM_SPI_MOUSE, p, now);
    case KVM_CTRL_MOUSE_ABS:
        if (n != 6 || p[0] > 7 || ((p[2] | p[4]) & 128) || p[5] == 128)
            return KVM_CTRL_INVALID;
        return input(c, KVM_SPI_MOUSE_ABS, p, now);
    case KVM_CTRL_RELEASE:
        return n ? KVM_CTRL_INVALID : release_inputs(c, now);
    case KVM_CTRL_SWITCH:
        return n != 1 || p[0] > 2 ? KVM_CTRL_INVALID : route_to(c, p[0], now);
    case KVM_CTRL_OLED_HEARTBEAT:
        if (n > 1 || (n && p[0] > 1)) return KVM_CTRL_INVALID;
        if (n && p[0] && c->oled_offline) {
            if (!oled_display(c, false)) return KVM_CTRL_I2C_ERROR;
            c->oled_offline = false;
        }
        c->oled_seen = true;
        c->oled_last_ms = now;
        return KVM_CTRL_OK;
    case KVM_CTRL_OLED_INIT:
    case KVM_CTRL_OLED_CHUNK:
    case KVM_CTRL_OLED_DISPLAY:
        if (!c->io.i2c || (c->io.oled_addr != 0x3c && c->io.oled_addr != 0x3d))
            return KVM_CTRL_UNSUPPORTED;
        if (op == KVM_CTRL_OLED_INIT) {
            if (n) return KVM_CTRL_INVALID;
            if (!oled_init(c)) return KVM_CTRL_I2C_ERROR;
            c->oled_user_off = c->oled_offline = false;
            c->oled_seen = true;
            c->oled_last_ms = now;
            return KVM_CTRL_OK;
        }
        if (op == KVM_CTRL_OLED_DISPLAY) {
            if (n != 1 || p[0] > 1) return KVM_CTRL_INVALID;
            if (!c->oled_ready) return KVM_CTRL_OLED_NOT_READY;
            if (!oled_display(c, p[0] != 0)) return KVM_CTRL_I2C_ERROR;
            c->oled_user_off = !p[0];
            c->oled_seen = true;
            c->oled_last_ms = now;
            return KVM_CTRL_OK;
        }
        if (n < 3 || p[0] > 3 || p[1] + n - 2 > 128) return KVM_CTRL_INVALID;
        if (!c->oled_ready) return KVM_CTRL_OLED_NOT_READY;
        if (!oled_chunk(c, p[0], p[1], p + 2, n - 2)) return KVM_CTRL_I2C_ERROR;
        c->oled_offline = false;
        c->oled_seen = true;
        c->oled_last_ms = now;
        return KVM_CTRL_OK;
    default:
        return c->io.maintenance && ((op >= 0x40 && op <= 0x46) || (op >= 0x48 && op <= 0x4f)) ?
               c->io.maintenance(c->io.ctx,op,p,n) : KVM_CTRL_INVALID;
    }
}

void kvm_controller_init(kvm_controller_t *c, const kvm_controller_io_t *io)
{
    memset(c, 0, sizeof *c);
    c->io = *io;
    c->sync_needed = true;
    (void)isolate(c);
}

void kvm_controller_tick(kvm_controller_t *c, uint32_t now_ms)
{
    if ((holding(c) && now_ms - c->last_input_ms >= KVM_CTRL_WATCHDOG_MS) ||
        (c->release_pending && now_ms - c->last_release_ms >= 100u))
        (void)release_inputs(c, now_ms);
}

void kvm_controller_usb_lost(kvm_controller_t *c)
{
    c->cached = false;
    if (holding(c) || c->release_pending) (void)release_inputs(c, c->last_input_ms);
    c->sync_needed = true;
    if (c->io.switch_carries_hid) (void)isolate(c);
}

void kvm_controller_report(kvm_controller_t *c, const uint8_t *req, size_t len,
                           uint8_t reply[KVM_CTRL_SIZE], uint32_t now_ms)
{
    kvm_controller_tick(c, now_ms);
    uint8_t seq = req && len >= 2 ? req[1] : 0;
    uint8_t op = req && len >= 3 ? req[2] : 0;
    uint8_t status = KVM_CTRL_BAD_REPORT;
    bool cache = false;
    if (req && len == KVM_CTRL_SIZE && req[0] == 0xa5 && req[3] <= KVM_CTRL_DATA &&
        kvm_spi_crc8(req, 63) == req[63] && all_zero(req + 4 + req[3], KVM_CTRL_DATA - req[3])) {
        if (c->cached && c->last_request[1] == seq) {
            if (!memcmp(c->last_request, req, KVM_CTRL_SIZE)) {
                memcpy(reply, c->last_reply, KVM_CTRL_SIZE);
                return;
            }
            status = KVM_CTRL_SEQ_CONFLICT;
        } else {
            status = execute(c, req, now_ms);
            memcpy(c->last_request, req, KVM_CTRL_SIZE);
            cache = true;
        }
    }
    memset(reply, 0, KVM_CTRL_SIZE);
    reply[0] = 0x5a;
    reply[1] = seq;
    reply[2] = status;
    reply[3] = 4;
    reply[4] = op;
    reply[5] = 1;
    reply[6] = c->route;
    reply[7] = (uint8_t)(c->oled_ready | (c->display_on << 1) |
                         (c->release_pending << 2) | ((c->io.oe != NULL) << 3) |
                         (c->oled_offline << 4));
    reply[63] = kvm_spi_crc8(reply, 63);
    if (cache) {
        memcpy(c->last_reply, reply, KVM_CTRL_SIZE);
        c->cached = true;
    }
}
