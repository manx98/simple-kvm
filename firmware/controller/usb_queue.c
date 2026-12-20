#include "usb_queue.h"
#include <string.h>

bool kvm_usb_queue_offer(kvm_usb_queue_t *q, const uint8_t *report, size_t len)
{
    if (q->state != KVM_USB_FREE || !report || len != KVM_CTRL_SIZE) return false;
    memcpy(q->packet, report, len);
    q->state = KVM_USB_REQUEST;
    return true;
}

void kvm_usb_queue_service(kvm_usb_queue_t *q, kvm_controller_t *c, uint32_t now,
                           kvm_usb_start_in_fn start_in, void *ctx)
{
    if (q->state == KVM_USB_REQUEST) {
        kvm_controller_report(c, q->packet, sizeof q->packet, q->packet, now);
        q->state = KVM_USB_REPLY;
    } else {
        kvm_controller_tick(c, now);
    }
    /* Retain the same bytes until completion. A busy IN never re-executes OUT. */
    if (q->state == KVM_USB_REPLY && start_in && start_in(ctx, q->packet, sizeof q->packet))
        q->state = KVM_USB_IN_FLIGHT;
}

void kvm_usb_queue_complete(kvm_usb_queue_t *q, bool delivered)
{
    if (q->state == KVM_USB_IN_FLIGHT)
        q->state = delivered ? KVM_USB_FREE : KVM_USB_REPLY;
}

void kvm_usb_queue_reset(kvm_usb_queue_t *q, kvm_controller_t *c)
{
    memset(q, 0, sizeof *q);
    kvm_controller_usb_lost(c);
}
