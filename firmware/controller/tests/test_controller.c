#include "../controller.h"
#include "../../shared/spi_protocol.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

enum fault { GOOD, DROP, STALE, BAD_CRC, BAD_PAD, REJECT, LOST_TX_STATUS };
typedef struct {
    kvm_controller_t c;
    uint8_t req[64], reply[64], ack[12], last_tx[12];
    uint8_t page, col, screen[4][128];
    unsigned spi_writes, polls, releases, motion, busy, i2c_calls, i2c_error_at;
    bool disconnected, fail_high, fail_low, fail_select, dead;
    char gpio[64];
    size_t gpio_n;
    enum fault fault;
    uint32_t now;
} mock_t;

static void record(mock_t *m, char event)
{
    assert(m->gpio_n + 1 < sizeof m->gpio);
    m->gpio[m->gpio_n++] = event;
    m->gpio[m->gpio_n] = 0;
}

static bool spi(void *ctx, const uint8_t *tx, uint8_t *rx)
{
    mock_t *m = ctx;
    assert(kvm_spi_valid(tx, 12, KVM_SPI_REQ));
    memcpy(rx, m->ack, 12);
    if (tx[2] == KVM_SPI_POLL) {
        ++m->polls;
        return !m->dead;
    }
    ++m->spi_writes;
    memcpy(m->last_tx, tx, 12);
    if (m->fault == DROP) return false;
    if (m->fault == STALE) return true;
    uint8_t code = m->fault == REJECT ? KVM_SPI_INVALID : KVM_SPI_OK;
    if (m->busy) { --m->busy; code = KVM_SPI_BUSY; }
    if (code == KVM_SPI_OK) {
        if (tx[2] == KVM_SPI_RELEASE) ++m->releases;
        if (tx[2] == KVM_SPI_MOUSE && (tx[4] || tx[5] || tx[6])) ++m->motion;
    }
    kvm_spi_pack(m->ack, KVM_SPI_ACK, tx[1], code, NULL);
    if (m->fault == BAD_CRC) m->ack[11] ^= 1;
    if (m->fault == BAD_PAD) {
        m->ack[3] = 1;
        m->ack[11] = kvm_spi_crc8(m->ack, 11);
    }
    return m->fault != LOST_TX_STATUS;
}

static void delay(void *ctx, uint32_t usec)
{
    if (usec == 20000) record(ctx, 'w');
    else if (usec == 10) record(ctx, 's');
    else assert(usec == 1000);
}

static bool oe(void *ctx, bool high)
{
    mock_t *m = ctx;
    record(m, high ? 'D' : 'E');
    if (high ? m->fail_high : m->fail_low) return false;
    m->disconnected = high;
    return true;
}

static bool select_route(void *ctx, bool high)
{
    mock_t *m = ctx;
    assert(m->disconnected);
    record(m, high ? '2' : '1');
    return !m->fail_select;
}

static bool write_i2c(void *ctx, uint8_t addr, const uint8_t *bytes, size_t n)
{
    mock_t *m = ctx;
    assert(addr == m->c.io.oled_addr && n >= 2 && n <= 58);
    if (++m->i2c_calls == m->i2c_error_at) return false;
    if (bytes[0] == 0x40) {
        assert(m->page < 4 && m->col + n - 1 <= 128);
        memcpy(&m->screen[m->page][m->col], bytes + 1, n - 1);
    } else if (n == 4) {
        assert(bytes[0] == 0 && (bytes[1] & 0xfc) == 0xb0 && bytes[2] <= 15);
        assert((bytes[3] & 0xf8) == 0x10);
        m->page = bytes[1] & 3;
        m->col = (uint8_t)(((bytes[3] & 7) << 4) | bytes[2]);
    } else {
        assert(bytes[0] == 0);
        if (n == 2) assert(bytes[1] == 0xae || bytes[1] == 0xaf);
        else assert(bytes[1] == 0xae && bytes[4] == 0xa8 && bytes[5] == 31);
    }
    return true;
}

static void start(mock_t *m)
{
    memset(m, 0, sizeof *m);
    memset(m->screen, 0xff, sizeof m->screen);
    kvm_spi_pack(m->ack, KVM_SPI_ACK, 0, KVM_SPI_NO_ACK, NULL);
    const kvm_controller_io_t io = {
        .ctx = m, .spi = spi, .delay_us = delay, .oe = oe,
        .select = select_route, .i2c = write_i2c, .oled_addr = 0x3c
    };
    kvm_controller_init(&m->c, &io);
    assert(m->disconnected && !strcmp(m->gpio, "D"));
}

static uint8_t repeat(mock_t *m)
{
    kvm_controller_report(&m->c, m->req, 64, m->reply, m->now);
    assert(m->reply[0] == 0x5a && m->reply[1] == m->req[1] && m->reply[3] == 4);
    assert(m->reply[4] == m->req[2] && m->reply[5] == 1);
    assert(kvm_spi_crc8(m->reply, 63) == m->reply[63]);
    for (unsigned i = 8; i < 63; ++i) assert(m->reply[i] == 0);
    return m->reply[2];
}

static uint8_t cmd(mock_t *m, uint8_t op, const uint8_t *payload, uint8_t n)
{
    assert(n <= 59);
    uint8_t seq = (uint8_t)(m->req[1] + 1);
    memset(m->req, 0, 64);
    m->req[0] = 0xa5; m->req[1] = seq; m->req[2] = op; m->req[3] = n;
    if (n) memcpy(m->req + 4, payload, n);
    m->req[63] = kvm_spi_crc8(m->req, 63);
    return repeat(m);
}

static const uint8_t move[] = {1, 127, 129, 1};
static const uint8_t key[] = {0x02, 0, 0x04, 0x65, 0, 0, 0, 0};

static void reports(void)
{
    mock_t m;
    start(&m);
    assert(kvm_controller_report_descriptor_size == 25);
    assert(cmd(&m, 0, NULL, 0) == 0 && m.reply[7] == 8);
    for (size_t n = 0; n < 64; ++n) {
        kvm_controller_report(&m.c, m.req, n, m.reply, 0);
        assert(m.reply[2] == KVM_CTRL_BAD_REPORT);
    }
    kvm_controller_report(&m.c, NULL, 0, m.reply, 0);
    assert(m.reply[2] == KVM_CTRL_BAD_REPORT);
    m.req[63] ^= 1;
    assert(repeat(&m) == KVM_CTRL_BAD_REPORT);
    m.req[10] = 1; m.req[63] = kvm_spi_crc8(m.req, 63);
    assert(repeat(&m) == KVM_CTRL_BAD_REPORT);
    m.req[3] = 60; m.req[63] = kvm_spi_crc8(m.req, 63);
    assert(repeat(&m) == KVM_CTRL_BAD_REPORT);
    uint8_t invalid[8] = {0, 1, 4, 4};
    assert(cmd(&m, 1, invalid, 8) == KVM_CTRL_INVALID);
    invalid[1] = 0;
    assert(cmd(&m, 1, invalid, 8) == KVM_CTRL_INVALID);
    invalid[2] = 3;
    assert(cmd(&m, 1, invalid, 8) == KVM_CTRL_INVALID);
    invalid[2] = 0x66;
    assert(cmd(&m, 1, invalid, 8) == KVM_CTRL_INVALID);
    invalid[2] = 128;
    assert(cmd(&m, 2, invalid, 4) == KVM_CTRL_INVALID);
    invalid[2] = 0; invalid[0] = 8;
    assert(cmd(&m, 2, invalid, 4) == KVM_CTRL_INVALID);
    assert(cmd(&m, 0xff, NULL, 0) == KVM_CTRL_INVALID);
    assert(m.spi_writes == 0);
    assert(cmd(&m, 2, move, 4) == 0 && m.motion == 1 && m.releases == 1);
    assert(repeat(&m) == 0 && m.motion == 1);
    m.req[5] = 0; m.req[63] = kvm_spi_crc8(m.req, 63);
    assert(repeat(&m) == KVM_CTRL_SEQ_CONFLICT && m.motion == 1);
    assert(cmd(&m, 3, NULL, 0) == 0 && m.releases == 2);
    kvm_controller_report(&m.c, m.req, 64, m.req, 0);
    assert(!memcmp(m.req, m.reply, 64));
}

static void spi_faults(void)
{
    mock_t m;
    for (enum fault f = DROP; f <= LOST_TX_STATUS; ++f) {
        start(&m);
        assert(cmd(&m, 3, NULL, 0) == 0);
        kvm_spi_pack(m.ack, KVM_SPI_ACK, m.c.next_seq, KVM_SPI_OK, NULL);
        uint8_t old_seq = m.ack[1];
        m.fault = f;
        uint8_t expected = f == REJECT ? KVM_CTRL_HID_REJECTED :
                           f == LOST_TX_STATUS ? KVM_CTRL_OK : KVM_CTRL_SPI_UNKNOWN;
        assert(cmd(&m, 2, move, 4) == expected);
        assert(m.last_tx[1] != old_seq && m.spi_writes == 2 && m.motion <= 1);
        assert(m.polls <= 7);
        assert(repeat(&m) == expected && m.motion <= 1);
    }
    start(&m);
    m.dead = true;
    assert(cmd(&m, 2, move, 4) == KVM_CTRL_SPI_UNKNOWN);
    assert(m.polls == 3 && m.spi_writes == 0 && m.reply[7] & 4);
    m.dead = false; m.now = 100;
    kvm_controller_tick(&m.c, m.now);
    assert(m.releases == 1);
    m.busy = 4;
    assert(cmd(&m, 2, move, 4) == KVM_CTRL_BUSY && m.motion == 0);
    assert(m.spi_writes == 5);
    m.busy = 3;
    assert(cmd(&m, 2, move, 4) == KVM_CTRL_OK && m.motion == 1);
    assert(m.spi_writes == 9);
    for (unsigned i = 0; i < 300; ++i)
        assert(cmd(&m, 2, move, 4) == 0);
    assert(m.motion == 301);
    kvm_spi_pack(m.ack, KVM_SPI_ACK, 0, KVM_SPI_NO_ACK, NULL);
    unsigned before = m.spi_writes;
    assert(cmd(&m, 0, NULL, 0) == KVM_CTRL_SPI_UNKNOWN);
    assert(m.spi_writes == before && m.reply[7] & 4);
}

static void timers(void)
{
    mock_t m;
    start(&m);
    m.now = UINT32_MAX - 600;
    assert(cmd(&m, 1, key, 8) == 0);
    assert(cmd(&m, 2, move, 4) == 0);
    m.now += 250;
    assert(cmd(&m, 0, NULL, 0) == 0 && m.motion == 1);
    assert(m.last_tx[2] == KVM_SPI_MOUSE && m.last_tx[3] == 1);
    assert(!m.last_tx[4] && !m.last_tx[5] && !m.last_tx[6]);
    m.now += 999;
    kvm_controller_tick(&m.c, m.now);
    assert(m.releases == 1);
    kvm_controller_tick(&m.c, ++m.now);
    assert(m.releases == 2);
    assert(cmd(&m, 1, key, 8) == 0);
    kvm_controller_usb_lost(&m.c);
    assert(m.releases == 3 && !m.c.cached);
}

static void switch_faults(void)
{
    mock_t m;
    const uint8_t first = 1, second = 2, off = 0, invalid = 3;
    start(&m);
    assert(cmd(&m, 0x10, &first, 1) == 0);
    assert(cmd(&m, 0x10, &first, 1) == 0);
    assert(cmd(&m, 0x10, &second, 1) == 0);
    kvm_controller_usb_lost(&m.c);
    assert(!m.disconnected && m.c.route == 2);
    assert(cmd(&m, 0x10, &off, 1) == 0 && m.disconnected && m.reply[6] == 0);
    assert(cmd(&m, 0x10, &invalid, 1) == KVM_CTRL_INVALID);
    assert(!strcmp(m.gpio, "DDw1sEDw2sED"));
    start(&m);
    m.fail_high = true;
    assert(cmd(&m, 0x10, &first, 1) == KVM_CTRL_SWITCH_ERROR && m.reply[6] == 255);
    assert(!strcmp(m.gpio, "DD"));
    m.fail_high = false; m.fail_select = true;
    assert(cmd(&m, 0x10, &first, 1) == KVM_CTRL_SWITCH_ERROR && m.reply[6] == 0);
    assert(!strcmp(m.gpio, "DDDw1"));
    m.fail_select = false; m.fail_low = true;
    assert(cmd(&m, 0x10, &second, 1) == KVM_CTRL_SWITCH_ERROR && m.disconnected);
    assert(!strcmp(m.gpio, "DDDw1Dw2sED"));
    m.c.io.oe = NULL;
    assert(cmd(&m, 0x10, &off, 1) == KVM_CTRL_UNSUPPORTED && !(m.reply[7] & 8));
    start(&m);
    m.c.io.switch_carries_hid = true;
    assert(cmd(&m, 1, key, 8) == KVM_CTRL_BUSY);
    assert(cmd(&m, 0x10, &first, 1) == 0);
    assert(cmd(&m, 1, key, 8) == 0);
    m.busy = 4;
    assert(cmd(&m, 0x10, &second, 1) == KVM_CTRL_BUSY && m.disconnected);
    assert(cmd(&m, 0x10, &second, 1) == 0);
    assert(cmd(&m, 2, move, 4) == 0);
    kvm_controller_usb_lost(&m.c);
    assert(m.disconnected);
}

static void oled(void)
{
    mock_t m;
    uint8_t chunk[59] = {3, 127, 0x7e};
    start(&m);
    assert(cmd(&m, 0x21, chunk, 3) == KVM_CTRL_OLED_NOT_READY);
    assert(cmd(&m, 0x20, NULL, 0) == 0 && (m.reply[7] & 3) == 3);
    assert(m.i2c_calls == 34);
    const uint8_t blank[4][128] = {{0}};
    assert(!memcmp(m.screen, blank, sizeof blank));
    assert(cmd(&m, 0x21, chunk, 3) == 0 && m.screen[3][127] == 0x7e);
    assert(cmd(&m, 0x21, chunk, 4) == KVM_CTRL_INVALID);
    chunk[0] = 4;
    assert(cmd(&m, 0x21, chunk, 3) == KVM_CTRL_INVALID);
    chunk[0] = 0; chunk[1] = 71;
    memset(chunk + 2, 0x55, 57);
    assert(cmd(&m, 0x21, chunk, 59) == 0 && !memcmp(m.screen[0] + 71, chunk + 2, 57));
    assert(cmd(&m, 0x22, chunk, 1) == 0 && (m.reply[7] & 3) == 1);
    m.i2c_error_at = m.i2c_calls + 2;
    assert(cmd(&m, 0x21, chunk, 59) == KVM_CTRL_I2C_ERROR && !(m.reply[7] & 3));
    assert(cmd(&m, 0x21, chunk, 59) == KVM_CTRL_OLED_NOT_READY);
    m.c.io.oled_addr = 0x3d;
    assert(cmd(&m, 0x20, NULL, 0) == 0);
    m.c.io.oled_addr = 0x78;
    assert(cmd(&m, 0x20, NULL, 0) == KVM_CTRL_UNSUPPORTED);
    for (unsigned i = 1; i <= 34; ++i) {
        start(&m); m.i2c_error_at = i;
        assert(cmd(&m, 0x20, NULL, 0) == KVM_CTRL_I2C_ERROR);
        assert(m.i2c_calls == i && !(m.reply[7] & 3));
    }
}

static void release_after_storage_reply(void)
{
    mock_t m;
    const uint8_t disk[KVM_SPI_PAYLOAD] = {0x55,0x66,0x77};
    start(&m);
    m.c.next_seq = 11;
    kvm_spi_pack(m.ack, KVM_SPI_ACK, 11, KVM_SPI_OK, disk);
    assert(cmd(&m, 3, NULL, 0) == KVM_CTRL_OK);
    assert(m.last_tx[1] != 11 && m.releases == 1 && !(m.reply[7] & 4));
    m.fault = BAD_PAD;
    assert(cmd(&m, 3, NULL, 0) == KVM_CTRL_SPI_UNKNOWN);
    assert(m.reply[7] & 4);
}

static void oled_offline(void)
{
    mock_t m;
    start(&m);
    kvm_controller_oled_idle(&m.c, 499u);
    assert(!m.i2c_calls);
    m.i2c_error_at = 1;
    kvm_controller_oled_idle(&m.c, 500u);
    assert(!m.c.oled_offline);
    kvm_controller_oled_idle(&m.c, 1000u);
    assert(m.c.oled_offline && m.c.display_on);
    assert(m.screen[1][22] == 0x46 && m.screen[1][104] == 0x41);
    const uint8_t blank[128] = {0};
    assert(!memcmp(m.screen[0],blank,128) && !memcmp(m.screen[3],blank,128));
    unsigned count = m.i2c_calls;
    kvm_controller_oled_idle(&m.c, 2000u);
    assert(m.i2c_calls == count);
    m.now = UINT32_MAX - 1000u;
    assert(cmd(&m,KVM_CTRL_OLED_HEARTBEAT,NULL,0) == 0 && (m.reply[7] & 16));
    assert(cmd(&m,KVM_CTRL_OLED_INIT,NULL,0) == 0 && !(m.reply[7] & 16));
    m.now += KVM_CTRL_OLED_TIMEOUT_MS - 1;
    kvm_controller_oled_idle(&m.c,m.now);
    assert(!m.c.oled_offline);
    assert(cmd(&m,KVM_CTRL_STATUS,NULL,0) == 0);
    kvm_controller_oled_idle(&m.c,++m.now);
    assert(m.c.oled_offline);
    const uint8_t one = 1, zero = 0;
    assert(cmd(&m,KVM_CTRL_OLED_HEARTBEAT,&one,1) == 0);
    assert(!m.c.oled_offline && !m.c.display_on);
    m.now += KVM_CTRL_OLED_TIMEOUT_MS;
    kvm_controller_oled_idle(&m.c,m.now);
    assert(m.c.oled_offline && m.c.display_on);
    assert(cmd(&m,KVM_CTRL_OLED_DISPLAY,&zero,1) == 0);
    m.now += KVM_CTRL_OLED_TIMEOUT_MS;
    count = m.i2c_calls;
    kvm_controller_oled_idle(&m.c,m.now);
    assert(m.i2c_calls == count && !m.c.display_on);
}

static void absolute_spi(void)
{
    mock_t m;
    start(&m);
    const uint8_t absolute[6] = { 1, 0x56, 0x12, 0xff, 0x7f, 0xff };
    const uint8_t invalid[6] = { 0, 0, 0x80, 0, 0, 0 };
    assert(cmd(&m, KVM_CTRL_MOUSE_ABS, invalid, 6) == KVM_CTRL_INVALID);
    assert(cmd(&m, KVM_CTRL_MOUSE_ABS, absolute, 5) == KVM_CTRL_INVALID);
    assert(cmd(&m, KVM_CTRL_MOUSE_ABS, absolute, 6) == KVM_CTRL_OK);
    assert(m.last_tx[2] == KVM_SPI_MOUSE_ABS && !memcmp(m.last_tx+3, absolute, 6));
    assert(!m.last_tx[9] && !m.last_tx[10]);
    assert(cmd(&m, KVM_CTRL_MOUSE, move, 4) == KVM_CTRL_BUSY);
    m.now += 300;
    assert(cmd(&m, KVM_CTRL_STATUS, NULL, 0) == KVM_CTRL_OK);
    assert(m.last_tx[2] == KVM_SPI_KEEPALIVE);
    assert(!memcmp(m.last_tx+3, (const uint8_t[8]){0}, 8));
    assert(cmd(&m, KVM_CTRL_RELEASE, NULL, 0) == KVM_CTRL_OK);
    assert(m.last_tx[2] == KVM_SPI_RELEASE);
    assert(cmd(&m, KVM_CTRL_MOUSE, move, 4) == KVM_CTRL_OK);
}

int main(void)
{
    absolute_spi();
    reports();
    spi_faults();
    timers();
    switch_faults();
    oled();
    oled_offline();
    release_after_storage_reply();
    puts("controller: framing, SPI faults, watchdog, RS2227 and OLED tests passed");
}
