#include "usbfs.h"
/* A zero identity is link-test only. usb_poll will not enable the pull-up.
 * This is a separate compilation unit so even a cross-check links the real
 * USB and application implementations. */
_Static_assert(KVM_VID >= 0 && KVM_VID < 65535, "Invalid VID");
_Static_assert(KVM_PID >= 0 && KVM_PID < 65535, "Invalid PID");
#if KVM_ENUMERATE
_Static_assert(KVM_VID > 0 && KVM_PID > 0 && KVM_PID != KVM_OTHER_PID,
               "Need authorized VID and two distinct, nonzero PIDs");
#else
_Static_assert(KVM_VID == 0 && KVM_PID == 0, "Cross-check must stay detached");
#endif
const usb_identity_t identity = {KVM_VID, KVM_PID};
