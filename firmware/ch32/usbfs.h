#ifndef KVM_USBFS_H
#define KVM_USBFS_H
#include "board.h"

typedef struct { uint16_t vid, pid; } usb_identity_t;
extern const usb_identity_t identity;

void usb_init(void);
void usb_poll(bool vbus_present);
bool usb_online(void);

#if KVM_U1
#include "../hid/kvm_hid.h"
extern kvm_hid_t target;
bool usb_take_link_change(void);
#else
#include "../controller/usb_queue.h"
bool usb_controller_idle(void);
#ifdef KVM_MSC
void usb_disk_service(bool (*read8)(uint32_t,uint8_t *));
#endif
void usb_controller_service(kvm_controller_t *app, uint32_t now);
#endif
#endif
