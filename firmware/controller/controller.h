#ifndef SIMPLE_KVM_CONTROLLER_H
#define SIMPLE_KVM_CONTROLLER_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

enum {
    KVM_CTRL_SIZE = 64, KVM_CTRL_DATA = 59,
    KVM_CTRL_STATUS = 0, KVM_CTRL_KEYBOARD = 1, KVM_CTRL_MOUSE = 2,
    KVM_CTRL_RELEASE = 3, KVM_CTRL_MOUSE_ABS = 0x08, KVM_CTRL_SWITCH = 0x10, KVM_CTRL_OLED_INIT = 0x20,
    KVM_CTRL_OLED_CHUNK = 0x21, KVM_CTRL_OLED_DISPLAY = 0x22,
    KVM_CTRL_OLED_HEARTBEAT = 0x23, KVM_CTRL_OLED_TIMEOUT_MS = 10000,
    KVM_CTRL_OK = 0, KVM_CTRL_BUSY = 1, KVM_CTRL_INVALID = 2,
    KVM_CTRL_BAD_REPORT = 3, KVM_CTRL_SPI_UNKNOWN = 4, KVM_CTRL_HID_REJECTED = 5,
    KVM_CTRL_I2C_ERROR = 6, KVM_CTRL_SWITCH_ERROR = 7, KVM_CTRL_UNSUPPORTED = 8,
    KVM_CTRL_OLED_NOT_READY = 9, KVM_CTRL_SEQ_CONFLICT = 10,
    KVM_CTRL_ROUTE_UNKNOWN = 255, KVM_CTRL_WATCHDOG_MS = 1000
};

/* Hooks run synchronously in the service loop, never from a USB ISR. Each
 * transaction must terminate even when the cable/device is absent. GPIO
 * arguments are electrical levels (true = high), not logical enables. */
typedef struct {
    void *ctx;
    bool (*spi)(void *ctx, const uint8_t *tx, uint8_t *rx); /* exactly 12 bytes, one CS */
    void (*delay_us)(void *ctx, uint32_t us);
    bool (*i2c)(void *ctx, uint8_t address7, const uint8_t *bytes, size_t n);
    bool (*oe)(void *ctx, bool high);       /* RS2227: high = both paths high-Z */
    bool (*select)(void *ctx, bool high);   /* high = channel 2 */
    uint8_t (*maintenance)(void *ctx, uint8_t op, const uint8_t *payload, size_t n);
    uint8_t oled_addr;                     /* 7-bit, 0x3c or 0x3d */
    bool switch_carries_hid;               /* false for an independent USB-A bus */
} kvm_controller_io_t;

typedef struct {
    kvm_controller_io_t io;
    uint8_t last_request[KVM_CTRL_SIZE], last_reply[KVM_CTRL_SIZE];
    uint8_t keyboard[8], buttons, next_seq, route;
    bool abs_mouse, cached, oled_ready, display_on, sync_needed, release_pending;
    bool oled_seen, oled_offline, oled_user_off;
    uint32_t last_input_ms, last_release_ms, oled_last_ms, oled_attempt_ms;
} kvm_controller_t;

extern const uint8_t kvm_controller_report_descriptor[];
extern const size_t kvm_controller_report_descriptor_size;

/* Init, tick, report and usb_lost must be serialized by the adapter.
 * Use a wrapping uint32_t millisecond clock; request and reply may alias. */
void kvm_controller_init(kvm_controller_t *c, const kvm_controller_io_t *io);
void kvm_controller_tick(kvm_controller_t *c, uint32_t now_ms);
void kvm_controller_report(kvm_controller_t *c, const uint8_t *request, size_t len,
                           uint8_t reply[KVM_CTRL_SIZE], uint32_t now_ms);
/* A hardware interlock dropped. Do not replay cached motion or reselect. */
void kvm_controller_route_lost(kvm_controller_t *c);
void kvm_controller_oled_idle(kvm_controller_t *c, uint32_t now_ms);
void kvm_controller_usb_lost(kvm_controller_t *c);
#endif
