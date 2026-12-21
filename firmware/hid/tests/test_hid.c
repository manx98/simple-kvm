#include "kvm_hid.h"
#include <assert.h>
#include <stdio.h>

typedef struct {
    bool busy[3];
    unsigned count[3];
    uint8_t last[3][8], len[3];
} usb_t;

static bool usb_send(void *ctx, uint8_t ep, const uint8_t *data, uint8_t n)
{
    usb_t *u = ctx;
    assert((ep == 0x81 && n == 8) || (ep == 0x82 && (n == 3 || n == 4)) || (ep == 0x83 && n == 6));
    unsigned i = ep - 0x81u;
    if (u->busy[i]) return false;
    u->count[i]++;
    u->len[i] = n;
    memcpy(u->last[i], data, n);
    return true;
}

static void ack(const kvm_hid_t *h, uint8_t seq, uint8_t code)
{
    uint8_t tx[12], expected[12];
    kvm_hid_spi_preload(h, tx);
    kvm_spi_pack(expected, 0x5a, seq, code, NULL);
    assert(memcmp(tx, expected, 12) == 0);
}

static void request(kvm_hid_t *h, uint8_t seq, uint8_t op,
                    const uint8_t *p, uint32_t ms)
{
    uint8_t rx[12];
    kvm_spi_pack(rx, 0xa5, seq, op, p);
    kvm_hid_spi_receive(h, rx, 12, ms);
}

static const uint8_t key[8] = {2,0,4,5,6,7,8,0x65};
static const uint8_t mouse[8] = {7,0x81,0x7f,0xff};
static const uint8_t empty[8] = {0};

static void test_spi(void)
{
    kvm_hid_t h;
    usb_t u = {0};
    kvm_hid_init(&h, usb_send, &u);
    ack(&h, 0, KVM_SPI_NO_ACK);
    request(&h, 1, KVM_SPI_KEYBOARD, key, 0);
    ack(&h, 1, KVM_SPI_BUSY);
    assert(!u.count[0]);
    kvm_hid_usb_configured(&h, true);
    ack(&h, 0, KVM_SPI_NO_ACK);
    uint8_t prior[12];
    kvm_hid_spi_preload(&h, prior);
    request(&h, 255, KVM_SPI_KEYBOARD, key, 5);
    assert(prior[2] == KVM_SPI_NO_ACK && u.count[0] == 1);
    assert(!memcmp(key, u.last[0], 8));
    request(&h, 9, KVM_SPI_POLL, NULL, 6);
    ack(&h, 255, KVM_SPI_OK);
    u.busy[1] = true;
    request(&h, 0, KVM_SPI_MOUSE, mouse, 7);
    ack(&h, 0, KVM_SPI_BUSY);
    u.busy[1] = false;
    kvm_hid_service(&h, 8); /* not deferred */
    assert(!u.count[1]);
    request(&h, 0, KVM_SPI_MOUSE, mouse, 9);
    ack(&h, 0, KVM_SPI_OK);
    request(&h, 0, KVM_SPI_MOUSE, mouse, 10);
    ack(&h, 0, KVM_SPI_OK);
    assert(u.count[1] == 1 && u.len[1] == 4 && !memcmp(u.last[1], mouse, 4));
    /* Same sequence, changed payload (controller restart), one endpoint blocked. */
    u.busy[1] = true;
    request(&h, 0, KVM_SPI_RELEASE, NULL, 15);
    ack(&h, 0, KVM_SPI_BUSY);
    assert(u.count[0] == 2 && !memcmp(u.last[0], empty, 8));
    assert(u.count[1] == 1);
    u.busy[0] = true;
    u.busy[1] = false;
    request(&h, 0, KVM_SPI_RELEASE, NULL, 16);
    ack(&h, 0, KVM_SPI_OK);
    assert(u.count[0] == 2 && u.count[1] == 2 && !memcmp(u.last[1], empty, 4));
    request(&h, 0, KVM_SPI_RELEASE, NULL, 17);
    assert(u.count[0] == 2 && u.count[1] == 2);
    kvm_hid_usb_configured(&h, false);
    ack(&h, 0, KVM_SPI_NO_ACK);
    request(&h, 0, KVM_SPI_RELEASE, NULL, 18);
    ack(&h, 0, KVM_SPI_BUSY);
}

static void test_invalid(void)
{
    kvm_hid_t h;
    usb_t u = {0};
    kvm_hid_init(&h, usb_send, &u);
    kvm_hid_usb_configured(&h, true);
    uint8_t rx[13];
    kvm_spi_pack(rx, 0xa5, 12, KVM_SPI_MOUSE, mouse);
    for (unsigned i = 0; i < 96; ++i) {
        rx[i / 8] ^= (uint8_t)(1u << (i % 8));
        kvm_hid_spi_receive(&h, rx, 12, 1);
        rx[i / 8] ^= (uint8_t)(1u << (i % 8));
    }
    for (size_t i = 0; i <= 13; ++i)
        if (i != 12) kvm_hid_spi_receive(&h, rx, i, 1);
    kvm_hid_spi_receive(&h, NULL, 12, 1);
    kvm_spi_pack(rx, 0x5a, 12, KVM_SPI_MOUSE, mouse);
    kvm_hid_spi_receive(&h, rx, 12, 1);
    ack(&h, 0, KVM_SPI_NO_ACK);
    static const uint8_t malformed[][9] = {
        {1,0,1}, {1,0,0,1}, {1,0,0,0x66}, {1,0,0,4,0,4},
        {2,8}, {2,0,0x80}, {2,0,0,0x80}, {2,0,0,0,0x80},
        {2,0,0,0,0,1}, {3,0,0,0,0,0,0,0,1}, {4,0,0,0x80}, {4,0,0,0,0,0x80}, {4,0,0,0,0,0,0x80}, {5,1}, {255}
    };
    for (unsigned i = 0; i < sizeof(malformed) / sizeof(malformed[0]); ++i) {
        request(&h, (uint8_t)i, malformed[i][0], malformed[i] + 1, 2);
        ack(&h, (uint8_t)i, KVM_SPI_INVALID);
    }
    assert(!u.count[0] && !u.count[1]);
}

static void test_timeout(void)
{
    kvm_hid_t h;
    usb_t u = {0};
    kvm_hid_init(&h, usb_send, &u);
    kvm_hid_usb_configured(&h, true);
    const uint32_t start = UINT32_MAX - 500;
    request(&h, 2, KVM_SPI_MOUSE, mouse, start - 1);
    request(&h, 3, KVM_SPI_KEYBOARD, key, start);
    request(&h, 3, KVM_SPI_KEYBOARD, key, start + 999);
    request(&h, 4, KVM_SPI_POLL, NULL, start + 999);
    kvm_hid_service(&h, start + 999);
    assert(u.count[0] == 1 && u.count[1] == 1);
    u.busy[0] = true;
    kvm_hid_service(&h, start + 1000);
    assert(u.count[0] == 1 && u.count[1] == 2 && !memcmp(u.last[1], empty, 4));
    u.busy[0] = false;
    kvm_hid_service(&h, start + 1001);
    assert(u.count[0] == 2 && !memcmp(u.last[0], empty, 8));
    request(&h, 3, KVM_SPI_KEYBOARD, key, start + 1002);
    assert(u.count[0] == 2); /* stale retry cannot re-press */
    request(&h, 4, KVM_SPI_KEYBOARD, key, start + 1003);
    assert(u.count[0] == 3);
    kvm_hid_usb_configured(&h, false);
    kvm_hid_service(&h, start + 3000);
    assert(!memcmp(h.current[0], empty, 8) && u.count[0] == 3);
}

static void test_class_requests(void)
{
    kvm_hid_t h;
    usb_t u = {0};
    kvm_hid_init(&h, usb_send, &u);
    uint8_t data[8] = {0};
    assert(kvm_hid_control(&h, 0xa1, 3, 0, 1, data, 1) < 0);
    kvm_hid_usb_configured(&h, true);
    assert(kvm_hid_control(&h, 0xa1, 3, 0, 1, data, 1) == 1 && data[0] == 1);
    assert(kvm_hid_control(&h, 0x21, 11, 0, 1, NULL, 0) == 0);
    assert(kvm_hid_control(&h, 0xa1, 3, 0, 0, data, 1) == 1 && data[0] == 1);
    assert(kvm_hid_control(&h, 0xa1, 3, 0, 1, data, 1) == 1 && data[0] == 0);
    request(&h, 5, KVM_SPI_MOUSE, mouse, 12);
    assert(u.len[1] == 3 && !memcmp(u.last[1], mouse, 3));
    assert(kvm_hid_control(&h, 0x21, 10, 0x0200, 1, NULL, 0) == 0);
    assert(kvm_hid_control(&h, 0xa1, 2, 0, 1, data, 1) == 1 && data[0] == 2);
    kvm_hid_service(&h, 19);
    assert(u.count[1] == 1);
    kvm_hid_service(&h, 20);
    assert(u.count[1] == 2 && u.last[1][0] == 7 && !memcmp(u.last[1]+1, empty, 2));
    assert(kvm_hid_control(&h, 0xa1, 1, 0x0100, 1, data, 8) == 3);
    assert(data[0] == 7 && data[1] == 0 && data[2] == 0);
    data[0] = 0xff;
    assert(kvm_hid_control(&h, 0x21, 9, 0x0200, 0, data, 1) == 0);
    assert(kvm_hid_control(&h, 0xa1, 1, 0x0200, 0, data, 1) == 1 && data[0] == 31);
    assert(kvm_hid_control(&h, 0x21, 9, 0x0200, 1, data, 1) < 0);
    assert(kvm_hid_control(&h, 0x21, 11, 2, 1, NULL, 0) < 0);
    assert(kvm_hid_control(&h, 0x21, 10, 1, 0, NULL, 0) < 0);
    assert(kvm_hid_control(&h, 0xa1, 3, 0, 256, data, 1) < 0);
    assert(kvm_hid_control(&h, 0xa1, 1, 0x0101, 1, data, 8) < 0);
    assert(kvm_hid_control(&h, 0xa1, 1, 0x0100, 1, NULL, 1) < 0);
    assert(kvm_hid_control(&h, 0x21, 9, 0x0200, 0, data, 2) < 0);
    kvm_hid_usb_configured(&h, false);
    assert(!h.leds && !h.idle[1] && h.protocol[1] == KVM_HID_REPORT);
}

/* Count main-item bits independently rather than trusting descriptor lengths. */
static void check_report(const uint8_t *d, size_t n, unsigned in, unsigned out)
{
    unsigned size = 0, count = 0, in_bits = 0, out_bits = 0, nesting = 0;
    for (size_t i = 0; i < n;) {
        uint8_t tag = d[i++];
        if (tag == 0xc0) { assert(nesting); --nesting; continue; }
        unsigned count_bytes=tag & 3u;
        if (count_bytes==3) count_bytes=4;
        assert(count_bytes && i+count_bytes<=n);
        uint8_t value = d[i];
        i+=count_bytes;
        switch (tag) {
        case 0xa1: ++nesting; break;
        case 0x75: size = value; break;
        case 0x95: count = value; break;
        case 0x81: in_bits += size * count; break;
        case 0x91: out_bits += size * count; break;
        case 0x85: assert(0 && "unexpected report ID");
        }
    }
    assert(!nesting && in_bits == in && out_bits == out);
}

static void test_descriptors(void)
{
    uint8_t d[18];
    assert(!kvm_hid_device_descriptor(0, 1, d));
    assert(kvm_hid_device_descriptor(0x1234, 0x5678, d));
    assert(d[7] == 64 && d[8] == 0x34 && d[11] == 0x56 && d[17] == 1);
    uint16_t n;
    const uint8_t *cfg = kvm_hid_descriptor(2, 0, &n);
    assert(cfg && cfg[2] == n && n == 84 && cfg[4] == 3);
    for (uint16_t i = 0; i < 3; ++i) {
        const uint8_t *iface = cfg + 9 + i * 25;
        const uint8_t *hid = kvm_hid_descriptor(0x21, i, &n);
        assert(iface[2] == i && iface[5] == 3 && iface[6] == (i<2) && iface[7] == (i<2 ? i+1 : 0));
        assert(hid == iface + 9 && n == 9 && hid[6] == 0x22);
        assert(hid[11] == 0x81+i && hid[13] == (i==2 ? 6 : i ? 4 : 8));
        const uint8_t *report = kvm_hid_descriptor(0x22, i, &n);
        assert(report && hid[7] == n);
        check_report(report, n, i==2 ? 48 : i ? 32 : 64, i ? 0 : 8);
    }
    assert(!kvm_hid_descriptor(0x21, 3, &n) && !n);
}

static void test_absolute(void)
{
    usb_t usb={0};
    kvm_hid_t h;
    kvm_hid_init(&h,usb_send,&usb);
    kvm_hid_usb_configured(&h,true);
    const uint8_t full[8]={1,0x54,0x11,0xff,0x7f,0xff};
    const uint8_t still[8]={0,0x54,0x11,0xff,0x7f,0};
    request(&h,1,KVM_SPI_MOUSE_ABS,full,1);
    ack(&h,1,KVM_SPI_OK);
    assert(usb.count[2]==1 && !memcmp(usb.last[2],full,6));
    request(&h,2,KVM_SPI_KEEPALIVE,NULL,600);
    ack(&h,2,KVM_SPI_OK);
    kvm_hid_service(&h,1100);
    assert(usb.count[2]==1);
    request(&h,3,KVM_SPI_RELEASE,NULL,1200);
    ack(&h,3,KVM_SPI_OK);
    assert(usb.count[2]==2 && !memcmp(usb.last[2],still,6));
    request(&h,4,KVM_SPI_MOUSE_ABS,full,1250);
    kvm_hid_service(&h,2250);
    assert(usb.count[2]==4 && !memcmp(usb.last[2],still,6));
    uint8_t data[8];
    assert(kvm_hid_control(&h,0xa1,1,0x0100,2,data,8)==6 && !memcmp(data,still,6));
    assert(kvm_hid_control(&h,0x21,11,0,2,NULL,0)<0);
}
int main(void)
{
    test_absolute();
    test_spi();
    test_invalid();
    test_timeout();
    test_class_requests();
    test_descriptors();
    puts("HID: SPI/retry, validation, watchdog, class requests, descriptors passed");
    return 0;
}
