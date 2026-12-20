#ifndef SIMPLE_KVM_CONTROLLER_USB_QUEUE_H
#define SIMPLE_KVM_CONTROLLER_USB_QUEUE_H

#include "controller.h"

/* Serialize this API in the main loop. The USB driver must NAK new OUTs as
 * soon as it has accepted one packet, until completion of its matching IN. */
typedef struct {
    enum { KVM_USB_FREE, KVM_USB_REQUEST, KVM_USB_REPLY, KVM_USB_IN_FLIGHT } state;
    uint8_t packet[KVM_CTRL_SIZE];
} kvm_usb_queue_t;

typedef bool (*kvm_usb_start_in_fn)(void *ctx, const uint8_t *report, size_t len);

/* Zero-initialize q before connecting. The board owns RX/EP0 DMA storage. */
bool kvm_usb_queue_offer(kvm_usb_queue_t *q, const uint8_t *report, size_t len);
void kvm_usb_queue_service(kvm_usb_queue_t *q, kvm_controller_t *c, uint32_t now,
                           kvm_usb_start_in_fn start_in, void *ctx);
void kvm_usb_queue_complete(kvm_usb_queue_t *q, bool delivered);
/* Cancel endpoint DMA and discard stale completion events before reset. */
void kvm_usb_queue_reset(kvm_usb_queue_t *q, kvm_controller_t *c);
#endif
