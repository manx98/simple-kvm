#ifndef KVM_MSC_READ_EXCHANGE_H
#define KVM_MSC_READ_EXCHANGE_H

#include <stdbool.h>
#include "../shared/spi_protocol.h"
enum { KVM_SPI_DISK_READ = 0x47, KVM_SPI_DISK_BLOCK = 0x50, KVM_SPI_DISK_CLOCK = 0x51,
       KVM_DISK_CHUNK = 128, KVM_DISK_HEADER = 4,
       KVM_DISK_BODY = KVM_DISK_HEADER + KVM_DISK_CHUNK,
       KVM_DISK_FRAME = KVM_DISK_BODY + 4, KVM_DISK_MARKER = 0x69 };

/* CRC-32/ISO-HDLC, two nibbles per byte. The small table bounds U1's
 * time between receiving the request and rearming its SPI slave. */
static inline uint32_t kvm_disk_crc32(const uint8_t p[KVM_DISK_BODY])
{
    static const uint32_t table[16] = {
        UINT32_C(0x00000000), UINT32_C(0x1db71064), UINT32_C(0x3b6e20c8), UINT32_C(0x26d930ac),
        UINT32_C(0x76dc4190), UINT32_C(0x6b6b51f4), UINT32_C(0x4db26158), UINT32_C(0x5005713c),
        UINT32_C(0xedb88320), UINT32_C(0xf00f9344), UINT32_C(0xd6d6a3e8), UINT32_C(0xcb61b38c),
        UINT32_C(0x9b64c2b0), UINT32_C(0x86d3d2d4), UINT32_C(0xa00ae278), UINT32_C(0xbdbdf21c)
    };
    uint32_t crc=UINT32_MAX;
    for (unsigned i=0;i<KVM_DISK_BODY;++i) {
        crc ^= p[i];
        crc=(crc>>4)^table[crc&15u];
        crc=(crc>>4)^table[crc&15u];
    }
    return ~crc;
}

/* Read only: the normal exchange can safely repeat an idempotent request
 * whose first attempt was ambiguous. Never use this for maintenance writes. */
static inline uint8_t kvm_disk_fast_read(
    bool (*spi)(void *, const uint8_t *, uint8_t *), uint8_t seq,
    const uint8_t data[KVM_SPI_PAYLOAD], uint8_t out[KVM_SPI_PAYLOAD])
{
    uint8_t tx[KVM_SPI_SIZE], ack[KVM_SPI_SIZE];
    kvm_spi_pack(tx,KVM_SPI_REQ,seq,KVM_SPI_DISK_READ,data);
    /* SPI is full-duplex: the request clocks out the PREVIOUS reply. If
     * it could be mistaken for our reply, retry using the slow exchange
     * that explicitly samples the peer's sequence before choosing one. */
    if (!spi(NULL,tx,ack) || !kvm_spi_valid(ack,sizeof ack,KVM_SPI_ACK) ||
        ack[1]==seq) return KVM_SPI_NO_ACK;
    kvm_spi_pack(tx,KVM_SPI_REQ,0,KVM_SPI_POLL,NULL);
    /* spi_transfer already imposes the normal inter-frame turnaround. */
    if (!spi(NULL,tx,ack) || !kvm_spi_valid(ack,sizeof ack,KVM_SPI_ACK) ||
        ack[1]!=seq || ack[2]==KVM_SPI_BUSY) return KVM_SPI_NO_ACK;
    if (ack[2]==KVM_SPI_OK) memcpy(out,ack+3,KVM_SPI_PAYLOAD);
    return ack[2];
}

#endif
