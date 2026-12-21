/* Simple-KVM USBFS, peripheral mode only. The SIE performs DMA and NAKs
 * subsequent tokens while UIF_TRANSFER is pending. Poll this driver even
 * during controller waits; never dispatch commands from USB packet handlers. */
#include "usbfs.h"
#include <string.h>
#if defined(KVM_MSC) && !KVM_U1
#include "../msc/bot.h"
#include "../msc/disk.h"
#endif

#define T_NAK USBFS_UEP_T_RES_NAK
#define R_NAK USBFS_UEP_R_RES_NAK
#define T_ONE USBFS_UEP_T_TOG
#define R_ONE USBFS_UEP_R_TOG
enum phase { IDLE, DATA_IN, ZERO_IN, STATUS_OUT, DATA_OUT, STATUS_IN, STALLED };
enum action { NONE, SET_ADDR, SET_CONFIG, SET_HALT, CLEAR_HALT, SET_ALT, SET_OUTPUT, RESET_DISK };
static struct {
    bool attached, suspended, changed;
#if defined(KVM_MSC) && !KVM_U1
    bool halt[6], busy[6];
#else
    bool halt[3 + KVM_U1], busy[3 + KVM_U1];
#endif
    uint8_t configured, address;
    enum phase phase;
    enum action commit;
    uint8_t argument;
    bool need_zlp;
#if KVM_U1
    const uint8_t *control_rest;
    uint16_t control_remaining;
#endif
} dev;
static _Alignas(4) uint8_t ep0[64], ep1[64], ep2[64];

#if KVM_U1
kvm_hid_t target;
enum { SECOND_EP = 0x82, INTERFACES = KVM_HID_INTERFACES, OUTPUT_SIZE = 1 };
static _Alignas(4) uint8_t ep3[64];
static uint8_t neutral_needed;
#else
#ifdef KVM_MSC
enum { SECOND_EP = 0x02, INTERFACES = 2, OUTPUT_SIZE = 64, DISK_IN = 3, DISK_OUT = 5 };
static _Alignas(4) uint8_t ep_disk_in[64], ep_disk_out[64];
static bot disk;
static uint32_t disk_epoch;
static void disk_response(bool data0)
{
    volatile uint16_t *tx=&USBFSD->UEP3_CTRL_H, *rx=&USBFSD->UEP5_CTRL_H;
    uint16_t t=data0?0:*tx&T_ONE, r=data0?0:*rx&R_ONE;
    bool active=dev.configured&&!dev.suspended;
    if (disk.state==BOT_DEAD && !dev.busy[DISK_IN])
        dev.halt[DISK_IN]=dev.halt[DISK_OUT]=true;
    *tx=t|R_NAK|(dev.halt[DISK_IN]?USBFS_UEP_T_RES_STALL:
                    active&&dev.busy[DISK_IN]?USBFS_UEP_T_RES_ACK:T_NAK);
    *rx=r|T_NAK|(dev.halt[DISK_OUT]?USBFS_UEP_R_RES_STALL:
                    active&&!dev.busy[DISK_IN]&&(disk.state==BOT_CBW||disk.state==BOT_DISCARD)?
                    USBFS_UEP_R_RES_ACK:R_NAK);
}
void usb_disk_service(bool (*read8)(uint32_t,uint8_t *))
{
    if (!usb_online()||dev.busy[DISK_IN]||dev.halt[DISK_IN]) return;
    uint32_t offset;
    if (bot_need(&disk,&offset)) {
        const uint32_t before=disk_epoch;
        uint8_t data[8];
        const bool ok=read8(offset,data);
        if (before!=disk_epoch||!usb_online()) return;
        bot_supply(&disk,ok?data:NULL);
    }
    uint16_t n;
    if (bot_in(&disk,ep_disk_in,&n)) {
        dma_barrier();
        USBFSD->UEP3_TX_LEN = n;
        dev.busy[DISK_IN]=true;
    }
    disk_response(false);
}
#else
enum { SECOND_EP = 0x02, INTERFACES = 1, OUTPUT_SIZE = 64 };
#endif
static kvm_usb_queue_t queue;
static struct {
    bool waiting, occupied, done;
    uint8_t idle, packet[64], last[64];
} box;
#endif

bool usb_online(void)
{
    return dev.attached && dev.configured && !dev.suspended && !dev.changed;
}

static void flags_clear(uint8_t bits)
{
#ifdef KVM_TEST_MMIO
    USBFSD->INT_FG &= (uint8_t)~bits; /* emulate write-one-to-clear */
#else
    USBFSD->INT_FG = bits;
#endif
}

static void endpoint_response(unsigned n, bool data0)
{
    volatile uint16_t *reg = n == 1 ? &USBFSD->UEP1_CTRL_H : &USBFSD->UEP2_CTRL_H;
#if KVM_U1
    if (n == 3) reg = &USBFSD->UEP3_CTRL_H;
#endif
    uint16_t toggle = data0 ? 0 : *reg & (T_ONE | R_ONE);
    bool active = dev.configured && !dev.suspended;
#if !KVM_U1
    if (n == 2) {
        /* Reserve the single command slot across BOTH interrupt OUT and
         * EP0 SET_REPORT (including its status stage). */
        bool allow = active && !dev.changed && !box.occupied && dev.commit != SET_OUTPUT;
        *reg = toggle | T_NAK | (dev.halt[n] ? USBFS_UEP_R_RES_STALL :
                                  allow ? USBFS_UEP_R_RES_ACK : R_NAK);
        return;
    }
#endif
    *reg = toggle | R_NAK | (dev.halt[n] ? USBFS_UEP_T_RES_STALL :
                              active && dev.busy[n] ? USBFS_UEP_T_RES_ACK : T_NAK);
}

static void refresh_endpoint(unsigned n,bool data0)
{
#if defined(KVM_MSC) && !KVM_U1
    if (n==DISK_IN||n==DISK_OUT) {
        if (data0) {
            if (n==DISK_IN) USBFSD->UEP3_CTRL_H &= ~T_ONE;
            else USBFSD->UEP5_CTRL_H &= ~R_ONE;
        }
        disk_response(false);
        return;
    }
#endif
    endpoint_response(n,data0);
}

static bool start_in(void *unused, uint8_t endpoint, const uint8_t *data, uint8_t length)
{
    (void)unused;
    unsigned n = endpoint & 0x7f;
    if (endpoint < 0x81 || endpoint > 0x81 + 2*KVM_U1 ||
        !usb_online() || dev.halt[n] || dev.busy[n] || length > 64) return false;
#if KVM_U1
    if (n == 3) memcpy(ep3, data, length);
    else
#endif
    memcpy(n == 1 ? ep1 : ep2, data, length);
    dma_barrier();
    if (n == 1) USBFSD->UEP1_TX_LEN = length;
#if KVM_U1
    else if (n == 3) USBFSD->UEP3_TX_LEN = length;
#endif
    else USBFSD->UEP2_TX_LEN = length;
    dev.busy[n] = true;
    endpoint_response(n, false);
    return true;
}

#if KVM_U1
bool usb_take_link_change(void)
{
    bool changed = dev.changed;
    dev.changed = false;
    return changed;
}
#else
static bool send_reply(void *unused, const uint8_t *report, size_t n)
{
    if (n != 64 || !start_in(unused, 0x81, report, 64)) return false;
    memcpy(box.last, report, 64);
    return true;
}

bool usb_controller_idle(void) { return !box.occupied && !dev.busy[1]; }

void usb_controller_service(kvm_controller_t *app, uint32_t now)
{
    if (dev.changed) {
        dev.changed = false;
        kvm_usb_queue_reset(&queue, app);
        endpoint_response(2, false);
        return;
    }
    if (box.done) {
        kvm_usb_queue_complete(&queue, true);
        box.done = box.occupied = false;
        endpoint_response(2, false);
    }
    if (box.waiting && kvm_usb_queue_offer(&queue, box.packet, 64))
        box.waiting = false;
    kvm_usb_queue_service(&queue, app, now, send_reply, NULL);
}

static void receive_command(const uint8_t *packet)
{
    if (!usb_online() || box.occupied) return;
    memcpy(box.packet, packet, 64);
    box.occupied = box.waiting = true;
}
#endif

static void abort_control(void)
{
    dev.phase = IDLE;
    dev.commit = NONE;
    dev.need_zlp = false;
    USBFSD->UEP0_CTRL_H = T_NAK | USBFS_UEP_R_RES_ACK;
}

static void configure(uint8_t value)
{
    dev.configured = value;
    dev.changed = true;
    dev.suspended = false;
    dev.halt[1] = dev.halt[2] = dev.busy[1] = dev.busy[2] = false;
    endpoint_response(1, true);
    endpoint_response(2, true);
#if KVM_U1
    dev.halt[3] = dev.busy[3] = false;
    endpoint_response(3, true);
    kvm_hid_usb_configured(&target, value != 0);
    neutral_needed = 0;
#else
    memset(&box, 0, sizeof box);
#ifdef KVM_MSC
    ++disk_epoch;
    bot_reset(&disk);
    dev.halt[DISK_IN]=dev.halt[DISK_OUT]=dev.busy[DISK_IN]=false;
    disk_response(true);
#endif
#endif
}

static void reset_bus(void)
{
    dev.address = 0;
    USBFSD->DEV_ADDR = 0;
    USBFSD->UEP4_1_MOD = USBFS_UEP1_TX_EN;
    USBFSD->UEP2_3_MOD = KVM_U1 ? USBFS_UEP2_TX_EN : USBFS_UEP2_RX_EN;
#if KVM_U1
    USBFSD->UEP2_3_MOD |= USBFS_UEP3_TX_EN;
    USBFSD->UEP3_DMA = (uint32_t)(uintptr_t)ep3;
#endif
    USBFSD->UEP0_DMA = (uint32_t)(uintptr_t)ep0;
    USBFSD->UEP1_DMA = (uint32_t)(uintptr_t)ep1;
    USBFSD->UEP2_DMA = (uint32_t)(uintptr_t)ep2;
#if defined(KVM_MSC) && !KVM_U1
    USBFSD->UEP2_3_MOD |= USBFS_UEP3_TX_EN;
    USBFSD->UEP567_MOD = USBFS_UEP5_RX_EN;
    USBFSD->UEP3_DMA = (uint32_t)(uintptr_t)ep_disk_in;
    USBFSD->UEP5_DMA = (uint32_t)(uintptr_t)ep_disk_out;
#endif
    abort_control();
    configure(0);
}

static void sleep_change(bool sleep)
{
    if (sleep == dev.suspended) return;
    dev.suspended = sleep;
    dev.changed = true;
    abort_control();
    /* Retain address, configuration, data toggles and class settings.
     * Do not deliver queued input/motion from before suspend on wake. */
    dev.busy[1] = dev.busy[2] = false;
#if KVM_U1
    dev.busy[3] = false;
    uint8_t leds = target.leds, idle[3], proto[2], absolute[5];
    bool abs_seen = target.abs_seen;
    memcpy(absolute, target.current[KVM_HID_ABS], 5);
    memcpy(idle, target.idle, 3);
    memcpy(proto, target.protocol, 2);
    kvm_hid_usb_configured(&target, dev.configured && !sleep);
    target.leds = leds;
    memcpy(target.idle, idle, 3);
    memcpy(target.current[KVM_HID_ABS], absolute, 5);
    target.abs_seen = abs_seen;
    memcpy(target.protocol, proto, 2);
    neutral_needed = target.configured ? (3u | (absolute[0] ? 4u : 0)) : 0;
    endpoint_response(3, false);
#else
    uint8_t idle = box.idle;
    memset(&box, 0, sizeof box);
    box.idle = idle;
#ifdef KVM_MSC
    disk_response(false);
#endif
#endif
    endpoint_response(1, false);
    endpoint_response(2, false);
}

static void stall(void)
{
    dev.phase = STALLED;
    dev.commit = NONE;
    USBFSD->UEP0_CTRL_H = R_ONE | T_ONE | USBFS_UEP_T_RES_STALL | USBFS_UEP_R_RES_STALL;
}

static void status_in(enum action action, uint8_t value)
{
    dev.phase = STATUS_IN;
    dev.commit = action;
    dev.argument = value;
    USBFSD->UEP0_TX_LEN = 0;
    USBFSD->UEP0_CTRL_H = T_ONE | R_NAK | USBFS_UEP_T_RES_ACK;
}

static void control_reply(const uint8_t *p, uint16_t n, uint16_t requested)
{
    if (!p || !n || (!KVM_U1 && n > 64) || !requested) { stall(); return; }
    if (n > requested) n = requested;
    dev.need_zlp = !(n & 63u) && requested > n;
#if KVM_U1
    /* Long descriptors point to static tables; request-local replies are <=64. */
    dev.control_remaining = n > 64 ? n - 64 : 0;
    if (n > 64) { dev.control_rest = p + 64; n = 64; }
#endif
    if (p != ep0) memcpy(ep0, p, n);
    dma_barrier();
    dev.phase = DATA_IN;
    USBFSD->UEP0_TX_LEN = n;
    USBFSD->UEP0_CTRL_H = T_ONE | R_NAK | USBFS_UEP_T_RES_ACK;
}

static void get_descriptor(uint8_t bm, uint16_t val, uint16_t idx, uint16_t n)
{
    uint8_t type = val >> 8;
    if (val & 0xff) { stall(); return; } /* one descriptor per type and interface */
    if (bm == 0x80 && !idx && type == 1) {
        uint16_t vid = identity.vid, pid = identity.pid;
#if KVM_U1
        if (!kvm_hid_device_descriptor(vid, pid, ep0)) { stall(); return; }
        control_reply(ep0, 18, n);
#else
        const uint8_t device[] = {
            18,1,0,2,0,0,0,64, (uint8_t)vid,vid>>8,(uint8_t)pid,pid>>8,
            0,1,0,0,0,1
        };
        control_reply(device, sizeof device, n);
#endif
        return;
    }
    if (!((bm == 0x80 && !idx && type == 2) ||
          (bm == 0x81 && idx < INTERFACES && (type == 0x21 || type == 0x22)))) {
        stall(); return;
    }
#if KVM_U1
    uint16_t size;
    const uint8_t *p = kvm_hid_descriptor(type, idx, &size);
    control_reply(p, size, n);
#else
    const uint8_t config[] = {
#ifdef KVM_MSC
        9,2,64,0,2,1,0,0x80,50,
#else
        9,2,41,0,1,1,0,0x80,50,
#endif /* J1 total descriptor budget 100 mA, includes direct J5 load */
        9,4,0,0,2,3,0,0,0,
        9,0x21,0x11,1,0,1,0x22,(uint8_t)kvm_controller_report_descriptor_size,0,
        7,5,0x81,3,64,0,1, 7,5,0x02,3,64,0,1
#ifdef KVM_MSC
        ,9,4,1,0,2,8,6,0x50,0,
        7,5,0x83,2,64,0,0, 7,5,0x05,2,64,0,0
#endif
    };
#ifdef KVM_MSC
    _Static_assert(sizeof config == 64, "U2 composite descriptor");
    if (type != 2 && idx != 0) { stall(); return; }
#else
    _Static_assert(sizeof config == 41, "U2 descriptor");
#endif
    if (type == 2) control_reply(config, sizeof config, n);
    else if (type == 0x21) control_reply(config + 18, 9, n);
    else control_reply(kvm_controller_report_descriptor, kvm_controller_report_descriptor_size, n);
#endif
}

static void class_setup(uint8_t bm, uint8_t req, uint16_t val, uint16_t idx, uint16_t n)
{
    if (!dev.configured || idx >= INTERFACES) { stall(); return; }
#if defined(KVM_MSC) && !KVM_U1
    if (idx==1) {
        static const uint8_t lun=0;
        if (bm==0xa1 && req==0xfe && !val && n==1) { control_reply(&lun,1,n);return; }
        if (bm==0x21 && req==0xff && !val && !n) { status_in(RESET_DISK,0);return; }
        stall();return;
    }
#endif
    if (bm == 0x21 && req == 9 && val == 0x0200 && idx == 0 && n == OUTPUT_SIZE) {
#if !KVM_U1
        if (box.occupied || dev.changed) { stall(); return; }
#endif
        dev.phase = DATA_OUT;
        dev.commit = SET_OUTPUT;
        USBFSD->UEP0_CTRL_H = R_ONE | T_NAK | USBFS_UEP_R_RES_ACK;
        return;
    }
#if KVM_U1
    if (bm == 0x21 && n) { stall(); return; }
    int r = kvm_hid_control(&target, bm, req, val, idx, ep0, n);
    if (r > 0 && bm == 0xa1) { control_reply(ep0, (uint16_t)r, n); return; }
    if (r == 0 && bm == 0x21) { status_in(NONE, 0); return; }
#else
    if (bm == 0xa1 && req == 1 && val == 0x0100) {
        control_reply(box.last, 64, n); return;
    }
    if (bm == 0xa1 && req == 2 && !val && n == 1) {
        control_reply(&box.idle, 1, n); return;
    }
    if (bm == 0x21 && req == 10 && !(val & 255) && !n) {
        box.idle = val >> 8; status_in(NONE, 0); return;
    }
#endif
    stall();
}

static uint16_t le16(const uint8_t *p) { return p[0] | ((uint16_t)p[1] << 8); }

static void setup(void)
{
    dev.phase = IDLE;
    dev.commit = NONE;
    dev.need_zlp = false;
    USBFSD->UEP0_CTRL_H = R_NAK | T_NAK;
    /* SETUP is a fixed eight-byte packet in EP0 DMA. RX_LEN is not
     * reliable for this event on CH32X03x; the WCH EVT reads EP0 directly. */
    uint8_t bm = ep0[0], req = ep0[1];
    uint16_t val = le16(ep0+2), idx = le16(ep0+4), n = le16(ep0+6);
    bool iface = dev.configured && idx < INTERFACES;
    bool endpoint = dev.configured && (idx == 0x81 || idx == SECOND_EP || (KVM_U1 && idx == 0x83)
#if defined(KVM_MSC) && !KVM_U1
        || idx==0x83 || idx==0x05
#endif
    );
    if (bm == 0xa1 || bm == 0x21) { class_setup(bm, req, val, idx, n); return; }
    if (req == 6) { get_descriptor(bm, val, idx, n); return; }
    if (bm == 0x00 && req == 5 && !idx && !n && val < 128 && !dev.configured) {
        status_in(SET_ADDR, val); return;
    }
    if (bm == 0x00 && req == 9 && !idx && !n && val <= 1 && dev.address) {
        status_in(SET_CONFIG, val); return;
    }
    if (bm == 0x80 && req == 8 && !val && !idx && n == 1 && dev.address) {
        control_reply(&dev.configured, 1, n); return;
    }
    if (!req && !val && n == 2) {
        uint8_t status[2] = {0,0};
        if (bm == 0x80 && !idx) status[0] = KVM_U1; /* J2 self powered from J1 */
        else if (bm == 0x82 && endpoint) status[0] = dev.halt[idx & 15];
        else if (!((bm == 0x81 && iface) || (bm == 0x82 && (idx == 0 || idx == 0x80)))) {
            stall(); return;
        }
        control_reply(status, 2, n); return;
    }
    if (bm == 2 && endpoint && !val && !n && (req == 1 || req == 3)) {
        status_in(req == 3 ? SET_HALT : CLEAR_HALT, idx & 15); return;
    }
    if (bm == 0x81 && iface && req == 10 && !val && n == 1) {
        uint8_t alt = 0; control_reply(&alt, 1, n); return;
    }
    if (bm == 1 && iface && req == 11 && !val && !n) {
        status_in(SET_ALT, idx); return;
    }
    stall();
}

static void control_in_done(void)
{
#if KVM_U1
    if (dev.phase == DATA_IN && dev.control_remaining) {
        unsigned n = dev.control_remaining > 64 ? 64 : dev.control_remaining;
        memcpy(ep0, dev.control_rest, n);
        dev.control_rest += n;
        dev.control_remaining -= n;
        dma_barrier();
        USBFSD->UEP0_TX_LEN = n;
        USBFSD->UEP0_CTRL_H = ((USBFSD->UEP0_CTRL_H ^ T_ONE) & T_ONE) | R_NAK | USBFS_UEP_T_RES_ACK;
        return;
    }
#endif
    if (dev.phase == DATA_IN && dev.need_zlp) {
        dev.phase = ZERO_IN;
        USBFSD->UEP0_TX_LEN = 0;
        USBFSD->UEP0_CTRL_H = ((USBFSD->UEP0_CTRL_H ^ T_ONE) & T_ONE) | R_NAK | USBFS_UEP_T_RES_ACK;
        return;
    }
    if (dev.phase == DATA_IN || dev.phase == ZERO_IN) {
        dev.phase = STATUS_OUT;
        USBFSD->UEP0_CTRL_H = R_ONE | T_NAK | USBFS_UEP_R_RES_ACK;
        return;
    }
    if (dev.phase != STATUS_IN) { stall(); return; }
    unsigned a = dev.argument;
    switch (dev.commit) {
    case SET_ADDR:
        dev.address = a;
        USBFSD->DEV_ADDR = a;
        break;
    case SET_CONFIG:
        configure(a);
        break;
    case SET_ALT:
        if (KVM_U1) {
            dev.halt[a + 1] = false;
            endpoint_response(a + 1, true);
        } else {
#if defined(KVM_MSC) && !KVM_U1
            if (a==1) {
                ++disk_epoch;bot_reset(&disk);
                dev.halt[DISK_IN]=dev.halt[DISK_OUT]=dev.busy[DISK_IN]=false;
                disk_response(true);
                break;
            }
#endif
            dev.halt[1] = dev.halt[2] = false;
            endpoint_response(1, true);
            endpoint_response(2, true);
        }
        break;
    case SET_HALT:
    case CLEAR_HALT:
        dev.halt[a] = dev.commit == SET_HALT;
        refresh_endpoint(a, !dev.halt[a]);
        break;
#if defined(KVM_MSC) && !KVM_U1
    case RESET_DISK:
        ++disk_epoch;bot_reset(&disk);dev.busy[DISK_IN]=false;disk_response(false);
        break;
#endif
    case SET_OUTPUT:
#if KVM_U1
        (void)kvm_hid_control(&target, 0x21, 9, 0x0200, 0, ep0, 1);
#else
        receive_command(ep0);
#endif
        break;
    default: break;
    }
    abort_control();
}

static void token(void)
{
    unsigned status = USBFSD->INT_ST, n = status & USBFS_UIS_ENDP_MASK;
    unsigned type = status & USBFS_UIS_TOKEN_MASK;
    dma_barrier();
    /* The endpoint field is not reliable when the SIE reports SETUP.
     * Match only the token kind, as in the vendor USBFS handler. */
    if (type == USBFS_UIS_TOKEN_SETUP) setup();
    else if (type == USBFS_UIS_TOKEN_IN && n == 0) control_in_done();
    else if (type == USBFS_UIS_TOKEN_OUT && (status & USBFS_UIS_TOG_OK)) {
        if (!n) {
            if (dev.phase == STATUS_OUT && !USBFSD->RX_LEN) abort_control();
            else if (dev.phase == DATA_OUT && USBFSD->RX_LEN == OUTPUT_SIZE)
                status_in(SET_OUTPUT, 0);
            else stall();
        }
#if !KVM_U1
        else if (n == 2) {
            USBFSD->UEP2_CTRL_H ^= R_ONE;
            if (USBFSD->RX_LEN == 64) receive_command(ep2);
        }
#ifdef KVM_MSC
        else if (n==DISK_OUT) {
            USBFSD->UEP5_CTRL_H ^= R_ONE;
            bot_out(&disk,ep_disk_out,USBFSD->RX_LEN,DISK_SECTORS);
            disk_response(false);
        }
#endif
#endif
    }
#if defined(KVM_MSC) && !KVM_U1
    else if (type==USBFS_UIS_TOKEN_IN && n==DISK_IN && dev.busy[DISK_IN]) {
        dev.busy[DISK_IN]=false;USBFSD->UEP3_CTRL_H^=T_ONE;disk_response(false);
    }
#endif
    else if (type == USBFS_UIS_TOKEN_IN && (n >= 1 && n <= 1 + 2*KVM_U1) && dev.busy[n]) {
        dev.busy[n] = false;
        if (n == 1) USBFSD->UEP1_CTRL_H ^= T_ONE;
#if KVM_U1
        else if (n == 3) USBFSD->UEP3_CTRL_H ^= T_ONE;
#endif
        else USBFSD->UEP2_CTRL_H ^= T_ONE;
        endpoint_response(n, false);
#if !KVM_U1
        box.done = true;
#endif
    }
#if !KVM_U1
    endpoint_response(2, false);
#endif
}

static void disconnect(void)
{
    AFIO->CTLR &= ~(AFIO_CTLR_USB_IOEN | AFIO_CTLR_UDP_PUE | AFIO_CTLR_UDM_PUE);
    GPIOC->CFGXR = (GPIOC->CFGXR & ~0xffu) | 0x44; /* float PC16/17, no pull-up */
    USBFSD->INT_EN = 0;
    USBFSD->UDEV_CTRL = 0;
    USBFSD->BASE_CTRL = USBFS_UC_RESET_SIE | USBFS_UC_CLR_ALL;
    dev.attached = false;
    reset_bus();
}

void usb_init(void)
{
#if KVM_U1
    kvm_hid_init(&target, start_in, NULL);
#endif
    disconnect();
}

void usb_poll(bool vbus_present)
{
    if (!vbus_present || !identity.vid || !identity.pid || identity.vid == 0xffff) {
        if (dev.attached) disconnect();
        return;
    }
    if (!dev.attached) {
        USBFSD->BASE_CTRL = 0;
        reset_bus();
        GPIOC->BSXR = BIT_AT(1); /* PC17 pull-up select */
        GPIOC->CFGXR = (GPIOC->CFGXR & ~0xffu) | 0x84;
        AFIO->CTLR = (AFIO->CTLR & ~(AFIO_CTLR_UDP_PUE | AFIO_CTLR_UDM_PUE)) |
                     AFIO_CTLR_USB_PHY_V33 | AFIO_CTLR_UDP_PUE | AFIO_CTLR_USB_IOEN;
        USBFSD->BASE_CTRL = USBFS_UC_DEV_PU_EN | USBFS_UC_INT_BUSY | USBFS_UC_DMA_EN;
        flags_clear(0xff);
        USBFSD->UDEV_CTRL = USBFS_UD_PD_DIS | USBFS_UD_PORT_EN;
        USBFSD->INT_EN = USBFS_UIE_SUSPEND | USBFS_UIE_BUS_RST | USBFS_UIE_TRANSFER;
        dev.attached = true;
        return;
    }
    uint8_t flags = USBFSD->INT_FG;
    if (flags & (USBFS_UIF_BUS_RST | USBFS_UIF_FIFO_OV)) {
        reset_bus();
        flags_clear(flags);
        return;
    }
    if (flags & USBFS_UIF_TRANSFER) {
        token();
        flags_clear(USBFS_UIF_TRANSFER);
    }
    if (flags & USBFS_UIF_SUSPEND) {
        sleep_change((USBFSD->MIS_ST & USBFS_UMS_SUSPEND) != 0);
        flags_clear(USBFS_UIF_SUSPEND);
    }
#if KVM_U1
    if (neutral_needed && usb_online()) {
        static const uint8_t empty[8];
        if ((neutral_needed & 1) && start_in(NULL, 0x81, empty, 8)) neutral_needed &= ~1u;
        if ((neutral_needed & 2) && start_in(NULL, 0x82, empty, target.protocol[1] ? 4 : 3))
            neutral_needed &= ~2u;
        if (neutral_needed & 4) {
            uint8_t *abs = target.current[KVM_HID_ABS];
            uint8_t release[6] = {0,abs[1],abs[2],abs[3],abs[4],0};
            if (start_in(NULL, KVM_HID_EP_ABS, release, 6)) {
                abs[0] = 0;
                neutral_needed &= ~4u;
            }
        }
    }
#endif
}
