#ifndef SIMPLE_KVM_SPI_PROTOCOL_H
#define SIMPLE_KVM_SPI_PROTOCOL_H

#include <stddef.h>
#include <stdint.h>
#include <string.h>

enum {
    KVM_SPI_SIZE = 12, KVM_SPI_PAYLOAD = 8, KVM_SPI_REQ = 0xa5, KVM_SPI_ACK = 0x5a,
    KVM_SPI_POLL = 0, KVM_SPI_KEYBOARD = 1, KVM_SPI_MOUSE = 2, KVM_SPI_RELEASE = 3, KVM_SPI_MOUSE_ABS = 4, KVM_SPI_KEEPALIVE = 5,
    KVM_SPI_OK = 0, KVM_SPI_BUSY = 1, KVM_SPI_INVALID = 2, KVM_SPI_NO_ACK = 255
};

static inline uint8_t kvm_spi_crc8(const uint8_t *bytes, size_t n)
{
    uint8_t crc = 0;
    for (size_t i = 0; i < n; ++i) {
        crc ^= bytes[i];
        for (unsigned bit = 0; bit < 8; ++bit)
            crc = (uint8_t)((uint8_t)(crc << 1) ^ ((crc & 0x80u) ? 0x07u : 0u));
    }
    return crc;
}

static inline void kvm_spi_pack(uint8_t dst[KVM_SPI_SIZE], uint8_t marker,
                                uint8_t seq, uint8_t code,
                                const uint8_t payload[KVM_SPI_PAYLOAD])
{
    dst[0] = marker;
    dst[1] = seq;
    dst[2] = code;
    if (payload) memmove(dst + 3, payload, KVM_SPI_PAYLOAD);
    else memset(dst + 3, 0, KVM_SPI_PAYLOAD);
    dst[KVM_SPI_SIZE - 1] = kvm_spi_crc8(dst, KVM_SPI_SIZE - 1);
}

static inline int kvm_spi_valid(const uint8_t *frame, size_t length, uint8_t marker)
{
    return frame && length == KVM_SPI_SIZE && frame[0] == marker &&
           frame[KVM_SPI_SIZE - 1] == kvm_spi_crc8(frame, KVM_SPI_SIZE - 1);
}

#endif
