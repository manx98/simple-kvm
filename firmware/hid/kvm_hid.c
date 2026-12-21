#include "kvm_hid.h"

static bool zero(const uint8_t *data, size_t n)
{
    while (n--) if (*data++) return false;
    return true;
}

static bool valid_payload(uint8_t op, const uint8_t *data)
{
    switch (op) {
    case KVM_SPI_KEYBOARD:
        if (data[1]) return false;
        for (unsigned i = 2; i < 8; ++i) {
            if (data[i] == 0) continue;
            /* 1..3 signal keyboard errors, not input keys. */
            if (data[i] < 4 || data[i] > 0x65) return false;
            for (unsigned j = 2; j < i; ++j)
                if (data[j] == data[i]) return false;
        }
        return true;
    case KVM_SPI_MOUSE:
        return data[0] < 8 && data[1] != 0x80 && data[2] != 0x80 &&
               data[3] != 0x80 && zero(data + 4, 4);
    case KVM_SPI_MOUSE_ABS:
        return data[0] < 8 && !((data[2] | data[4]) & 0x80) && data[5] != 0x80 && zero(data+6, 2);
    case KVM_SPI_KEEPALIVE:
    case KVM_SPI_RELEASE:
        return zero(data, KVM_SPI_PAYLOAD);
    default:
        return false;
    }
}

void kvm_hid_init(kvm_hid_t *h, kvm_hid_send_fn send, void *context)
{
    memset(h, 0, sizeof(*h));
    h->send = send;
    h->context = context;
    h->protocol[0] = h->protocol[1] = KVM_HID_REPORT;
    kvm_spi_pack(h->ack, KVM_SPI_ACK, 0, KVM_SPI_NO_ACK, NULL);
}

void kvm_hid_usb_configured(kvm_hid_t *h, bool configured)
{
    kvm_hid_init(h, h->send, h->context);
    h->configured = configured;
}

void kvm_hid_spi_preload(const kvm_hid_t *h, uint8_t tx[KVM_SPI_SIZE])
{
    memcpy(tx, h->ack, KVM_SPI_SIZE);
}

static bool emit(kvm_hid_t *h, unsigned iface, const uint8_t *report, uint32_t now)
{
    uint8_t endpoint = KVM_HID_EP_KEYBOARD + iface;
    uint8_t n = iface == KVM_HID_ABS ? 6 : iface ? (h->protocol[iface] == KVM_HID_BOOT ? 3 : 4) : 8;
    if (!h->send || !h->send(h->context, endpoint, report, n)) return false;
    /* Relative movement is a one-shot delta, not part of the idle state. */
    if (iface == KVM_HID_ABS) {
        if (report != h->current[iface]) memcpy(h->current[iface], report, 5);
        h->abs_seen = true;
    } else if (iface == KVM_HID_MOUSE) h->current[iface][0] = report[0];
    else if (report != h->current[iface]) memcpy(h->current[iface], report, 8);
    h->sent_ms[iface] = now;
    return true;
}

static const uint8_t neutral[8] = {0};

static bool clear_report(kvm_hid_t *h, unsigned iface, uint32_t now)
{
    if (iface != KVM_HID_ABS) return emit(h, iface, neutral, now);
    if (!h->current[iface][0]) return true;
    uint8_t report[6] = {0};
    memcpy(report+1, h->current[iface]+1, 4);
    return emit(h, iface, report, now);
}

static bool submit(kvm_hid_t *h, uint8_t op, const uint8_t *data, uint32_t now)
{
    if (!h->configured) return false;
    if (op == KVM_SPI_RELEASE) {
        /* One blocked endpoint must not delay the other. Keep partial progress
         * across BUSY retries; never ACK until both neutral reports are armed. */
        for (unsigned i = 0; i < KVM_HID_INTERFACES; ++i) {
            uint8_t mask = (uint8_t)(1u << i);
            if (!(h->released & mask) && clear_report(h, i, now))
                h->released |= mask;
        }
        if (h->released != 7) return false;
    } else if (op != KVM_SPI_KEEPALIVE &&
               !emit(h, op == KVM_SPI_MOUSE_ABS ? KVM_HID_ABS : op == KVM_SPI_MOUSE ? KVM_HID_MOUSE : 0, data, now)) {
        return false;
    }
    h->released = 0;
    h->last_input_ms = now;
    return true;
}

void kvm_hid_spi_receive(kvm_hid_t *h, const uint8_t *rx,
                         size_t length, uint32_t now_ms)
{
    /* The sequence number is not trustworthy after an integrity failure.
     * Leave the previous ACK available for polling and same-frame retries. */
    if (!kvm_spi_valid(rx, length, KVM_SPI_REQ) || rx[2] == KVM_SPI_POLL)
        return;
    uint8_t status;
    if (!valid_payload(rx[2], rx + 3)) {
        status = KVM_SPI_INVALID;
    } else if (!memcmp(h->accepted, rx, KVM_SPI_SIZE)) {
        status = KVM_SPI_OK; /* no duplicate movement or watchdog extension */
    } else if (submit(h, rx[2], rx + 3, now_ms)) {
        memcpy(h->accepted, rx, KVM_SPI_SIZE);
        status = KVM_SPI_OK;
    } else {
        status = KVM_SPI_BUSY;
    }
    kvm_spi_pack(h->ack, KVM_SPI_ACK, rx[1], status, NULL);
}

void kvm_hid_service(kvm_hid_t *h, uint32_t now_ms)
{
    if (!h->configured) return;
    bool timeout = (uint32_t)(now_ms - h->last_input_ms) >= KVM_HID_HOLD_MS;
    for (unsigned i = 0; i < KVM_HID_INTERFACES; ++i) {
        if (timeout && (i == KVM_HID_ABS ? h->current[i][0] != 0 : !zero(h->current[i], 8))) {
            /* If busy, the state is unchanged and the next tick retries. */
            (void)clear_report(h, i, now_ms);
        } else if (h->idle[i] && (i != KVM_HID_ABS || h->abs_seen) &&
                   (uint32_t)(now_ms - h->sent_ms[i]) >= 4u * h->idle[i]) {
            (void)emit(h, i, h->current[i], now_ms);
        }
    }
}
