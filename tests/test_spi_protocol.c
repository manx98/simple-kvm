#include "../firmware/shared/spi_protocol.h"
#include <assert.h>
int main(void)
{
    uint8_t frame[KVM_SPI_SIZE];
    const uint8_t data[KVM_SPI_PAYLOAD] = {0x02, 0, 4, 0, 0, 0, 0, 0};
    assert(kvm_spi_crc8((const uint8_t *)"123456789", 9) == 0xf4);
    kvm_spi_pack(frame, KVM_SPI_REQ, 17, KVM_SPI_KEYBOARD, data);
    assert(kvm_spi_valid(frame, sizeof frame, KVM_SPI_REQ));
    assert(frame[1] == 17 && frame[2] == 1 && !memcmp(frame + 3, data, sizeof data));
    assert(!kvm_spi_valid(frame, sizeof frame, KVM_SPI_ACK));
    assert(!kvm_spi_valid(frame, sizeof frame - 1, KVM_SPI_REQ));
    frame[9] ^= 1;
    assert(!kvm_spi_valid(frame, sizeof frame, KVM_SPI_REQ));
    kvm_spi_pack(frame, KVM_SPI_ACK, 17, KVM_SPI_OK, NULL);
    assert(kvm_spi_valid(frame, sizeof frame, KVM_SPI_ACK));
    for (unsigned i = 3; i < 11; ++i) assert(frame[i] == 0);
}
