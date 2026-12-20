#include "../usb_queue.h"
#include "../../shared/spi_protocol.h"
#include <assert.h>
#include <stdio.h>

typedef struct {
    unsigned writes, sends;
    bool ready;
    uint8_t reply[64];
} mock_t;

static bool i2c(void *ctx, uint8_t addr, const uint8_t *data, size_t n)
{
    mock_t *m = ctx;
    assert(n == 2 && data[0] == 0 && data[1] == 0xae && addr == 0x3c);
    ++m->writes;
    return true;
}

static bool start_in(void *ctx, const uint8_t *data, size_t n)
{
    mock_t *m = ctx;
    assert(n == 64 && data[0] == 0x5a && data[2] == 0);
    if (m->sends++ == 0) memcpy(m->reply, data, 64);
    else assert(!memcmp(m->reply, data, 64));
    return m->ready;
}

int main(void)
{
    mock_t m = {0};
    kvm_controller_t c;
    const kvm_controller_io_t io = { .ctx = &m, .i2c = i2c, .oled_addr = 0x3c };
    kvm_controller_init(&c, &io);
    c.oled_ready = true;
    kvm_usb_queue_t q = {0};
    uint8_t req[64] = {0xa5, 5, 0x22, 1, 0};
    req[63] = kvm_spi_crc8(req, 63);
    assert(!kvm_usb_queue_offer(&q, req, 63));
    assert(kvm_usb_queue_offer(&q, req, 64));
    assert(!kvm_usb_queue_offer(&q, req, 64));
    req[1]++; /* original DMA buffer no longer needed */
    req[63] = kvm_spi_crc8(req, 63);
    kvm_usb_queue_service(&q, &c, 0, start_in, &m);
    assert(m.writes == 1 && m.reply[1] == 5 && m.sends == 1 && q.state == KVM_USB_REPLY);
    assert(!kvm_usb_queue_offer(&q, req, 64));
    m.ready = true;
    kvm_usb_queue_service(&q, &c, 1, start_in, &m);
    kvm_usb_queue_service(&q, &c, 2, start_in, &m);
    assert(q.state == KVM_USB_IN_FLIGHT && m.sends == 2 && m.writes == 1);
    assert(!kvm_usb_queue_offer(&q, req, 64));
    kvm_usb_queue_complete(&q, false);
    kvm_usb_queue_service(&q, &c, 3, start_in, &m);
    assert(m.sends == 3 && m.writes == 1);
    kvm_usb_queue_complete(&q, true);
    assert(kvm_usb_queue_offer(&q, req, 64));
    kvm_usb_queue_reset(&q, &c);
    kvm_usb_queue_service(&q, &c, 4, start_in, &m);
    assert(m.writes == 1 && !c.cached && q.state == KVM_USB_FREE);
    assert(kvm_usb_queue_offer(&q, req, 64));
    m.sends = 0;
    kvm_usb_queue_service(&q, &c, 5, start_in, &m);
    assert(m.writes == 2 && q.state == KVM_USB_IN_FLIGHT);
    kvm_usb_queue_reset(&q, &c);
    kvm_usb_queue_complete(&q, true);
    assert(q.state == KVM_USB_FREE && !c.cached);
    puts("controller USB: backpressure, retries, completion and reset passed");
}
