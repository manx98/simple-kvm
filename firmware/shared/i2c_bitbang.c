#include "i2c_bitbang.h"

enum { HALF_US = 5, STRETCH_MAX_US = 1000, MAX_WRITE = 66 };

static bool clock_up(const kvm_i2c_gpio_t *bus)
{
    bus->scl(bus->context, true);
    for (unsigned elapsed = 0; elapsed < STRETCH_MAX_US; elapsed += HALF_US) {
        if (bus->read_scl(bus->context)) {
            bus->delay_us(bus->context, HALF_US);
            return true;
        }
        bus->delay_us(bus->context, HALF_US);
    }
    return false;
}

static bool send_byte(const kvm_i2c_gpio_t *bus, uint8_t byte)
{
    for (unsigned mask = 128; mask != 0; mask >>= 1) {
        bus->sda(bus->context, (byte & mask) != 0);
        bus->delay_us(bus->context, HALF_US);
        if (!clock_up(bus)) return false;
        bus->scl(bus->context, false);
    }
    bus->sda(bus->context, true);
    bus->delay_us(bus->context, HALF_US);
    if (!clock_up(bus)) return false;
    const bool ack = !bus->read_sda(bus->context);
    bus->scl(bus->context, false);
    return ack;
}

bool kvm_i2c_gpio_write(const kvm_i2c_gpio_t *bus, uint8_t addr,
                        const uint8_t *bytes, size_t n)
{
    if (!bus || !bus->scl || !bus->sda || !bus->read_scl || !bus->read_sda ||
        !bus->delay_us || addr < 8 || addr > 0x77 || !bytes || !n || n > MAX_WRITE)
        return false;
    bus->sda(bus->context, true);
    bool ok = clock_up(bus) && bus->read_sda(bus->context);
    if (!ok) return false; /* Bus not idle; both lines remain released. */
    bus->sda(bus->context, false);
    bus->delay_us(bus->context, HALF_US);
    bus->scl(bus->context, false);
    ok = send_byte(bus, (uint8_t)(addr << 1));
    for (size_t i = 0; ok && i < n; ++i) ok = send_byte(bus, bytes[i]);

    /* Generate STOP even after NACK or timeout, then release our outputs. */
    bus->scl(bus->context, false);
    bus->sda(bus->context, false);
    bus->delay_us(bus->context, HALF_US);
    const bool stopped = clock_up(bus);
    bus->sda(bus->context, true);
    bus->delay_us(bus->context, HALF_US);
    return ok && stopped && bus->read_sda(bus->context);
}
