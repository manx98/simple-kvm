#include "kvm_hid.h"

/* USB HID 1.11, Appendix B. Each interface has its own interrupt IN endpoint
 * and no report IDs. Keyboard LEDs use SET_REPORT over the control pipe. */
static const uint8_t keyboard_report[] = {
    0x05,0x01, 0x09,0x06, 0xA1,0x01, /* Generic Desktop / Keyboard */
    0x05,0x07, 0x19,0xE0, 0x29,0xE7, 0x15,0x00, 0x25,0x01,
    0x75,0x01, 0x95,0x08, 0x81,0x02, /* modifier bitset */
    0x75,0x08, 0x95,0x01, 0x81,0x01, /* reserved */
    0x05,0x08, 0x19,0x01, 0x29,0x05, 0x75,0x01, 0x95,0x05, 0x91,0x02,
    0x75,0x03, 0x95,0x01, 0x91,0x01, /* 5 LEDs + 3 padding bits */
    0x05,0x07, 0x19,0x00, 0x29,0x65, 0x15,0x00, 0x25,0x65,
    0x75,0x08, 0x95,0x06, 0x81,0x00, /* 6-key rollover */
    0xC0
};

static const uint8_t mouse_report[] = {
    0x05,0x01, 0x09,0x02, 0xA1,0x01, 0x09,0x01, 0xA1,0x00,
    0x05,0x09, 0x19,0x01, 0x29,0x03, 0x15,0x00, 0x25,0x01,
    0x75,0x01, 0x95,0x03, 0x81,0x02,
    0x75,0x05, 0x95,0x01, 0x81,0x01,
    0x05,0x01, 0x09,0x30, 0x09,0x31, 0x09,0x38, /* X, Y, wheel */
    0x15,0x81, 0x25,0x7F, 0x75,0x08, 0x95,0x03, 0x81,0x06,
    0xC0,0xC0
};

/* Generic Desktop / Mouse: absolute X/Y, relative scroll wheel. */
static const uint8_t abs_report[] = {
    0x05,0x01, 0x09,0x02, 0xA1,0x01, 0x09,0x01, 0xA1,0x00,
    0x05,0x09, 0x19,0x01, 0x29,0x03, 0x15,0, 0x25,1,
    0x75,1, 0x95,3, 0x81,0x02, 0x75,5, 0x95,1, 0x81,0x01,
    0x05,0x01, 0x09,0x30, 0x09,0x31,
    0x15,0, 0x26,0xff,0x7f, 0x75,16, 0x95,2, 0x81,0x02,
    0x09,0x38, 0x15,0x81, 0x25,0x7f, 0x75,8, 0x95,1, 0x81,0x06,
    0xC0,0xC0
};

enum { CONFIG_SIZE = 84, KEYBOARD_HID_OFFSET = 18 };
static const uint8_t configuration[] = {
    9,2, CONFIG_SIZE,0, KVM_HID_INTERFACES,1,0, 0xc0,0,  /* Self-powered from J1; no J2 VBUS connection */
    9,4, KVM_HID_KEYBOARD,0,1, 3,1,1, 0,
    9,0x21, 0x11,0x01, 0,1,0x22, sizeof(keyboard_report),0,
    7,5, KVM_HID_EP_KEYBOARD,3, 8,0,1,
    9,4, KVM_HID_MOUSE,0,1, 3,1,2, 0,
    9,0x21, 0x11,0x01, 0,1,0x22, sizeof(mouse_report),0,
    7,5, KVM_HID_EP_MOUSE,3, 4,0,1,
    9,4, KVM_HID_ABS,0,1, 3,0,0, 0,
    9,0x21, 0x11,0x01, 0,1,0x22, sizeof(abs_report),0,
    7,5, KVM_HID_EP_ABS,3, 6,0,1
};
_Static_assert(sizeof(configuration) == CONFIG_SIZE, "USB configuration size");

bool kvm_hid_device_descriptor(uint16_t vid, uint16_t pid, uint8_t dst[18])
{
    /* Intentionally no borrowed or made-up VID/PID. */
    if (!vid || vid == 0xffff || !dst) return false;
    const uint8_t device[] = {
        18,1,0x00,0x02,0,0,0,64,
        (uint8_t)vid, (uint8_t)(vid >> 8), (uint8_t)pid, (uint8_t)(pid >> 8),
        0x01,0x01,0,0,0,1
    };
    memcpy(dst, device, sizeof(device));
    return true;
}

const uint8_t *kvm_hid_descriptor(uint8_t type, uint16_t index, uint16_t *length)
{
    *length = 0;
    if (type == 2 && index == 0) {
        *length = sizeof(configuration);
        return configuration;
    }
    if (index >= KVM_HID_INTERFACES) return NULL;
    if (type == 0x21) {
        *length = 9;
        return configuration + KEYBOARD_HID_OFFSET + 25 * index;
    }
    if (type == 0x22) {
        if (index == KVM_HID_ABS) { *length = sizeof(abs_report); return abs_report; }
        *length = index ? sizeof(mouse_report) : sizeof(keyboard_report);
        return index ? mouse_report : keyboard_report;
    }
    return NULL;
}

int kvm_hid_control(kvm_hid_t *h, uint8_t request_type, uint8_t request,
                    uint16_t value, uint16_t index, uint8_t *data, uint16_t length)
{
    if (!h->configured || index >= KVM_HID_INTERFACES || (length && !data)) return -1;
    if (request_type == 0xA1 && length != 0) {
        switch (request) {
        case 1: /* GET_REPORT: high byte = report type; report ID must be 0 */
            if (value == 0x0200 && index == KVM_HID_KEYBOARD) {
                data[0] = h->leds;
                return 1;
            }
            if (value == 0x0100) {
                uint16_t n = index == KVM_HID_ABS ? 6 : index ? (h->protocol[index] ? 4 : 3) : 8;
                if (length < n) n = length;
                memcpy(data, h->current[index], n);
                return n;
            }
            break;
        case 2: /* GET_IDLE */
        case 3: /* GET_PROTOCOL */
            if (value != 0 || (request == 3 && index == KVM_HID_ABS)) return -1;
            data[0] = request == 2 ? h->idle[index] : h->protocol[index];
            return 1;
        }
    } else if (request_type == 0x21) {
        switch (request) {
        case 9: /* SET_REPORT: keyboard output LEDs */
            if (index || value != 0x0200 || length != 1) return -1;
            h->leds = data[0] & 0x1Fu;
            return 0;
        case 10: /* SET_IDLE: upper byte is in 4 ms units */
            if ((value & 0xffu) || length) return -1;
            h->idle[index] = (uint8_t)(value >> 8);
            return 0;
        case 11: /* SET_PROTOCOL */
            if (value > 1 || length || index == KVM_HID_ABS) return -1;
            h->protocol[index] = (uint8_t)value;
            return 0;
        }
    }
    return -1;
}
