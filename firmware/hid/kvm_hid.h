#ifndef SIMPLE_KVM_HID_H
#define SIMPLE_KVM_HID_H

#include <stdbool.h>
#include "../shared/spi_protocol.h"

/* Two boot interfaces and one report-only absolute mouse. All calls must
 * be serialized by the board; never change an active SPI DMA buffer in place. */
enum {
    KVM_HID_KEYBOARD = 0, KVM_HID_MOUSE = 1, KVM_HID_ABS = 2, KVM_HID_INTERFACES = 3,
    KVM_HID_EP_KEYBOARD = 0x81, KVM_HID_EP_MOUSE = 0x82, KVM_HID_EP_ABS = 0x83,
    KVM_HID_BOOT = 0, KVM_HID_REPORT = 1, KVM_HID_HOLD_MS = 1000
};

/* true: data has been copied/armed; false: no transfer, retry later.
 * The pointed-to bytes expire when the callback returns. */
typedef bool (*kvm_hid_send_fn)(void *context, uint8_t endpoint,
                                const uint8_t *data, uint8_t length);

typedef struct {
    kvm_hid_send_fn send;
    void *context;
    uint8_t ack[KVM_SPI_SIZE], accepted[KVM_SPI_SIZE];
    uint8_t current[3][8]; /* absolute coords persist, never relative deltas */
    uint32_t last_input_ms, sent_ms[3];
    uint8_t protocol[2], idle[3], leds, released;
    bool abs_seen;
    bool configured;
} kvm_hid_t;

void kvm_hid_init(kvm_hid_t *h, kvm_hid_send_fn send, void *context);
/* Call on configuration, bus reset, and disconnect. Not for USB suspend. */
void kvm_hid_usb_configured(kvm_hid_t *h, bool configured);
/* Preload while NSS is high. After its rising edge pass the entire frame, or
 * a non-12 length for a short/overrun transfer. POLL never consumes an ACK. */
void kvm_hid_spi_preload(const kvm_hid_t *h, uint8_t tx[KVM_SPI_SIZE]);
void kvm_hid_spi_receive(kvm_hid_t *h, const uint8_t *rx,
                         size_t length, uint32_t now_ms);
void kvm_hid_service(kvm_hid_t *h, uint32_t now_ms);

/* USB adapter: handles descriptors and class requests only. USB stack owns
 * standard enumeration, EP0 status stages, stalls and endpoint toggles. */
bool kvm_hid_device_descriptor(uint16_t vid, uint16_t pid, uint8_t dst[18]);
const uint8_t *kvm_hid_descriptor(uint8_t type, uint16_t index, uint16_t *length);
/* Supply wIndex (interface), wValue and wLength in CPU order. IN: data points
 * to writable space for at least min(wLength, 8); OUT: actual wLength bytes.
 * Returns IN byte count, 0 for successful OUT, or -1 to STALL. */
int kvm_hid_control(kvm_hid_t *h, uint8_t request_type, uint8_t request,
                    uint16_t value, uint16_t index, uint8_t *data, uint16_t length);

#endif
