#ifndef SIMPLE_KVM_WCH_COMPOSITEKM_H
#define SIMPLE_KVM_WCH_COMPOSITEKM_H

#include "../kvm_hid.h"

typedef struct {
    kvm_hid_t hid;
    _Alignas(4) uint8_t tx[KVM_SPI_SIZE];
    _Alignas(4) uint8_t rx[KVM_SPI_SIZE];
} kvm_wch_hid_t;

/* Board owns clocks, GPIO, SPI DMA/interrupts and the USBFS IRQ. Serialize
 * these functions, control requests and kvm_hid_service(). */
void kvm_wch_hid_init(kvm_wch_hid_t *port);
/* On reset/disconnect first cancel any in-progress SPI transfer. */
void kvm_wch_hid_configure(kvm_wch_hid_t *port, bool configured);
/* With NSS HIGH and DMA stopped, consume rx and prepare tx for next NSS.
 * fault includes OVR, RXNE after a full DMA buffer, and any DMA error. */
void kvm_wch_hid_end_frame(kvm_wch_hid_t *port, size_t count, bool fault,
                           uint32_t now_ms);

#endif
