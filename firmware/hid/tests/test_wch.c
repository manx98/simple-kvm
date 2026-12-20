#include "ports/wch_compositekm.h"
#include "ch32x035_usbfs_device.h"
#include <assert.h>
#include <stdio.h>

static fake_usbfs_t regs;
fake_usbfs_t *USBFSD = &regs;
volatile uint8_t USBFS_DevConfig, USBFS_DevEnumStatus, USBFS_DevSleepStatus;
volatile uint8_t USBFS_Endp_Busy[8];
static uint8_t error, last[8], ep;
static unsigned calls;

uint8_t USBFS_Endp_DataUp(uint8_t endpoint, uint8_t *data, uint16_t n, uint8_t mode)
{
    assert(mode == DEF_UEP_CPY_LOAD);
    assert((endpoint == 1 && n == 8) || (endpoint == 2 && n == 4));
    if (error) return 1;
    ep = endpoint;
    memcpy(last, data, n);
    ++calls;
    return 0;
}

int main(void)
{
    kvm_wch_hid_t p;
    kvm_wch_hid_init(&p);
    assert(p.tx[2] == KVM_SPI_NO_ACK);
    USBFS_DevConfig = USBFS_DevEnumStatus = 1;
    kvm_wch_hid_configure(&p, true);
    const uint8_t mouse[8] = {1,2,3,4};
    kvm_spi_pack(p.rx, KVM_SPI_REQ, 3, KVM_SPI_MOUSE, mouse);
    kvm_wch_hid_end_frame(&p, 12, true, 0);
    kvm_wch_hid_end_frame(&p, 11, false, 1);
    assert(p.tx[2] == KVM_SPI_NO_ACK && !calls);
    USBFS_DevSleepStatus = 2;
    kvm_wch_hid_end_frame(&p, 12, false, 2);
    assert(p.tx[2] == KVM_SPI_BUSY && !calls);
    USBFS_DevSleepStatus = 0;
    USBFS_Endp_Busy[2] = 1;
    kvm_wch_hid_end_frame(&p, 12, false, 3);
    assert(p.tx[2] == KVM_SPI_BUSY && !calls);
    USBFS_Endp_Busy[2] = 0;
    regs.UEP2_CTRL_H = USBFS_UEP_T_RES_STALL;
    kvm_wch_hid_end_frame(&p, 12, false, 4);
    assert(p.tx[2] == KVM_SPI_BUSY && !calls);
    regs.UEP2_CTRL_H = 0;
    error = 1;
    kvm_wch_hid_end_frame(&p, 12, false, 5);
    assert(p.tx[2] == KVM_SPI_BUSY && !calls);
    error = 0;
    kvm_wch_hid_end_frame(&p, 12, false, 6);
    assert(kvm_spi_valid(p.tx, 12, KVM_SPI_ACK));
    assert(p.tx[1] == 3 && p.tx[2] == KVM_SPI_OK && calls == 1);
    assert(ep == 2 && !memcmp(last, mouse, 4));
    const uint8_t keyboard[8] = {2,0,4};
    kvm_spi_pack(p.rx, KVM_SPI_REQ, 4, KVM_SPI_KEYBOARD, keyboard);
    kvm_wch_hid_end_frame(&p, 12, false, 7);
    assert(ep == 1 && !memcmp(last, keyboard, 8) && calls == 2);
    kvm_wch_hid_configure(&p, false);
    assert(p.tx[2] == KVM_SPI_NO_ACK && !p.hid.configured);
    puts("HID: WCH CompositeKM binding passed (mock USBFS)");
    return 0;
}
