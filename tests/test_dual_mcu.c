#include "../firmware/controller/controller.h"
#include "../firmware/hid/kvm_hid.h"
#include "../firmware/shared/spi_protocol.h"
#include <assert.h>
#include <stdbool.h>
#include <string.h>

struct Bus {
    kvm_hid_t hid;
    uint32_t time_us;
    unsigned transfers, move_reports, oled_bytes;
    bool oe_high, gpio_select;
    uint8_t oled_last;
    uint8_t keyboard[8];
    uint8_t mouse[4];
};

static bool usb_send(void *context, uint8_t ep, const uint8_t *data, uint8_t length)
{
    struct Bus *b = context;
    if (ep == 0x81 && length == 8) memcpy(b->keyboard, data, length);
    if (ep == 0x82 && length >= 3 && length <= 4) {
        memset(b->mouse, 0, sizeof b->mouse);
        memcpy(b->mouse, data, length);
        if (data[1] || data[2] || (length == 4 && data[3])) ++b->move_reports;
    }
    return true;
}

static bool transfer(void *context, const uint8_t *tx, uint8_t *rx)
{
    struct Bus *b = context;
    ++b->transfers;
    kvm_hid_spi_preload(&b->hid, rx);
    kvm_hid_spi_receive(&b->hid, tx, KVM_SPI_SIZE, b->time_us / 1000);
    kvm_hid_service(&b->hid, b->time_us / 1000);
    return true;
}

static void delay_us(void *context, uint32_t usec)
{
    struct Bus *b = context;
    b->time_us += usec;
    kvm_hid_service(&b->hid, b->time_us / 1000);
}

static bool i2c_write(void *context, uint8_t address, const uint8_t *bytes, size_t n)
{
    struct Bus *b = context;
    assert(address == 0x3c && n > 1 && (bytes[0] == 0x00 || bytes[0] == 0x40));
    if (bytes[0] == 0x40) {
        b->oled_bytes += (unsigned)(n - 1);
        b->oled_last = bytes[n - 1];
    }
    return true;
}

static bool set_oe(void *context, bool high)
{
    struct Bus *b = context;
    b->oe_high = high;
    return true;
}

static bool set_select(void *context, bool high)
{
    struct Bus *b = context;
    assert(b->oe_high); /* Never change routing with either USB path enabled. */
    b->gpio_select = high;
    return true;
}

static uint8_t command(kvm_controller_t *c, struct Bus *b, uint8_t seq, uint8_t op,
                       const uint8_t *data, size_t n, bool corrupt)
{
    uint8_t req[64] = {0xa5, seq, op, (uint8_t)n};
    uint8_t rep[64];
    if (n) memcpy(req + 4, data, n);
    req[63] = kvm_spi_crc8(req, 63);
    if (corrupt) req[63] ^= 1;
    kvm_controller_report(c, req, sizeof req, rep, b->time_us / 1000);
    assert(rep[0] == 0x5a && rep[1] == seq && rep[63] == kvm_spi_crc8(rep, 63));
    assert(rep[3] == 4 && rep[4] == op && rep[5] == 1);
    return rep[2];
}

int main(void)
{
    struct Bus b = {0};
    const uint8_t mouse[4] = {0, 22, (uint8_t)-8, 1};
    const uint8_t key[8] = {2, 0, 4, 0, 0, 0, 0, 0};
    const uint8_t p1 = 1, p2 = 2, off = 0;
    const kvm_controller_io_t io = {
        .ctx = &b, .spi = transfer, .delay_us = delay_us, .oe = set_oe,
        .select = set_select, .i2c = i2c_write, .oled_addr = 0x3c, .switch_carries_hid = false
    };
    kvm_controller_t c;
    kvm_hid_init(&b.hid, usb_send, &b);
    kvm_hid_usb_configured(&b.hid, true);
    kvm_hid_service(&b.hid, 0);
    kvm_controller_init(&c, &io);
    assert(b.oe_high);
    assert(command(&c, &b, 1, 0x10, &p1, 1, false) == 0);
    assert(!b.oe_high && !b.gpio_select);
    assert(command(&c, &b, 2, 0x10, &p2, 1, false) == 0);
    assert(!b.oe_high && b.gpio_select);
    assert(command(&c, &b, 3, 0x10, &off, 1, false) == 0);
    assert(b.oe_high);
    assert(command(&c, &b, 4, 2, mouse, sizeof mouse, true) != 0);
    assert(b.move_reports == 0);
    assert(command(&c, &b, 5, 2, mouse, sizeof mouse, false) == 0);
    assert(b.move_reports == 1 && !memcmp(b.mouse, mouse, sizeof mouse));
    const unsigned transfers = b.transfers;
    assert(command(&c, &b, 5, 2, mouse, sizeof mouse, false) == 0);
    assert(b.transfers == transfers && b.move_reports == 1);
    assert(command(&c, &b, 6, 1, key, sizeof key, false) == 0);
    assert(!memcmp(b.keyboard, key, sizeof key));
    assert(command(&c, &b, 7, 3, NULL, 0, false) == 0);
    for (size_t i = 0; i < sizeof b.keyboard; ++i) assert(b.keyboard[i] == 0);
    assert(command(&c, &b, 8, 1, key, sizeof key, false) == 0);
    /* HID itself must release if the control MCU disappears. */
    b.time_us += 1100000;
    kvm_hid_service(&b.hid, b.time_us / 1000);
    for (size_t i = 0; i < sizeof b.keyboard; ++i) assert(b.keyboard[i] == 0);
    const uint8_t pixels[] = {3, 127, 0x7e};
    assert(command(&c, &b, 9, 0x21, pixels, sizeof pixels, false) != 0);
    assert(command(&c, &b, 10, 0x20, NULL, 0, false) == 0);
    assert(b.oled_bytes == 512);
    assert(command(&c, &b, 11, 0x21, pixels, sizeof pixels, false) == 0);
    assert(b.oled_bytes == 513 && b.oled_last == 0x7e);
}
