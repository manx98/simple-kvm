/* WCH CH32X035 EVT/EXAM/USB/USBFS/DEVICE/CompositeKM endpoint binding.
 * Use only with these IN endpoints configured: EP1 keyboard, EP2 mouse. */
#include "wch_compositekm.h"
#include "ch32x035_usbfs_device.h"

static bool wch_send(void *context, uint8_t ep, const uint8_t *data, uint8_t n)
{
    (void)context;
    if (USBFS_DevConfig != 1 || !USBFS_DevEnumStatus || (USBFS_DevSleepStatus & 2u))
        return false;
    uint8_t endpoint = (uint8_t)(ep & 0x7fu);
    if (USBFS_Endp_Busy[endpoint]) return false;
    uint8_t ctrl = ep == KVM_HID_EP_KEYBOARD ?
                   USBFSD->UEP1_CTRL_H : USBFSD->UEP2_CTRL_H;
    if ((ctrl & USBFS_UEP_T_RES_MASK) == USBFS_UEP_T_RES_STALL) return false;

    /* The WCH API takes a mutable pointer. Copy mode copies to the fixed
     * DMA buffer before returning, unlike DMA_LOAD which would retain it. */
    uint8_t temporary[8];
    memcpy(temporary, data, n);
    return USBFS_Endp_DataUp(endpoint, temporary, n, DEF_UEP_CPY_LOAD) == 0;
}

void kvm_wch_hid_init(kvm_wch_hid_t *port)
{
    kvm_hid_init(&port->hid, wch_send, NULL);
    kvm_hid_spi_preload(&port->hid, port->tx);
}

void kvm_wch_hid_configure(kvm_wch_hid_t *port, bool configured)
{
    kvm_hid_usb_configured(&port->hid, configured);
    kvm_hid_spi_preload(&port->hid, port->tx);
}

void kvm_wch_hid_end_frame(kvm_wch_hid_t *port, size_t count, bool fault,
                           uint32_t now_ms)
{
    if (!fault) kvm_hid_spi_receive(&port->hid, port->rx, count, now_ms);
    kvm_hid_spi_preload(&port->hid, port->tx);
}
