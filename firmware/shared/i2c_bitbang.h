#ifndef SIMPLE_KVM_I2C_BITBANG_H
#define SIMPLE_KVM_I2C_BITBANG_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/* For GPIO I2C on the controller. false pulls low; true MUST only release
 * the pin (input or open-drain high), never drive high. External pull-ups
 * must be to a voltage valid on both sides. Pass the actual 7-bit address. */
typedef struct {
    void *context;
    void (*scl)(void *ctx, bool released);
    void (*sda)(void *ctx, bool released);
    bool (*read_scl)(void *ctx);
    bool (*read_sda)(void *ctx);
    void (*delay_us)(void *ctx, uint32_t us);
} kvm_i2c_gpio_t;

bool kvm_i2c_gpio_write(const kvm_i2c_gpio_t *bus, uint8_t addr,
                        const uint8_t *bytes, size_t n);
#endif
