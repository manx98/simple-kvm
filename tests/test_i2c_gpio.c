#include "../firmware/shared/i2c_bitbang.h"
#include <assert.h>

struct Wires {
    bool clock, data, started, failed_ack, force_clock_low;
    unsigned clocks, waited;
    uint8_t seen[2];
};

static void scl(void *ctx, bool released)
{
    struct Wires *w = ctx;
    if (!w->clock && released && w->started) {
        unsigned clock = w->clocks++;
        if (clock < 18 && clock % 9 < 8)
            w->seen[clock / 9] = (uint8_t)((w->seen[clock / 9] << 1) | w->data);
    }
    w->clock = released;
}

static void sda(void *ctx, bool released)
{
    struct Wires *w = ctx;
    if (w->data && !released && w->clock) w->started = true;
    if (!w->data && released && w->clock) w->started = false;
    w->data = released;
}

static bool read_scl(void *ctx)
{
    struct Wires *w = ctx;
    return w->clock && !w->force_clock_low;
}

static bool read_sda(void *ctx)
{
    struct Wires *w = ctx;
    if (w->started && w->clock && w->clocks && w->clocks % 9 == 0)
        return w->failed_ack;
    return w->data;
}

static void delay(void *ctx, uint32_t us) { ((struct Wires *)ctx)->waited += us; }

int main(void)
{
    struct Wires w = {.clock = true, .data = true};
    const kvm_i2c_gpio_t bus = {&w, scl, sda, read_scl, read_sda, delay};
    const uint8_t b = 0xae;
    assert(kvm_i2c_gpio_write(&bus, 0x3c, &b, 1));
    assert(w.seen[0] == 0x78 && w.seen[1] == 0xae);
    assert(w.clock && w.data && !w.started);

    w = (struct Wires){.clock = true, .data = true, .failed_ack = true};
    assert(!kvm_i2c_gpio_write(&bus, 0x3c, &b, 1));
    assert(w.clocks == 10 && w.clock && w.data && !w.started);

    w = (struct Wires){.clock = true, .data = true, .force_clock_low = true};
    assert(!kvm_i2c_gpio_write(&bus, 0x3c, &b, 1));
    assert(w.waited == 1000 && w.clock && w.data);
}
