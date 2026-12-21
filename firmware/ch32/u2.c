/* U2: J1 control device, SPI master, software I2C, data-only switch.
 * PA1 directly drives RS2227XN /OE; J5 VBUS is hard-wired to J1. */
#include "usbfs.h"
#include "../shared/i2c_bitbang.h"
#include "../shared/spi_protocol.h"
#ifdef KVM_SINGLE_UPDATE
#include "../update/update.h"
#ifdef KVM_MSC
#include "../msc/disk.h"
#endif
#include <string.h>
#endif

_Static_assert(KVM_OLED_ADDR == 0x3c || KVM_OLED_ADDR == 0x3d, "SSD1306 address");
#ifndef KVM_SPI_GAP_US
#define KVM_SPI_GAP_US 200
#endif
_Static_assert(KVM_SPI_GAP_US >= 200 && KVM_SPI_GAP_US <= 2000, "SPI frame gap out of range");
#ifndef KVM_SPI_DIV
#define KVM_SPI_DIV 128
#endif
#if KVM_SPI_DIV == 128
#define KVM_SPI_BAUD_BITS (SPI_CTLR1_BR_2 | SPI_CTLR1_BR_1)
#elif KVM_SPI_DIV == 256
#define KVM_SPI_BAUD_BITS (SPI_CTLR1_BR_2 | SPI_CTLR1_BR_1 | SPI_CTLR1_BR_0)
#else
#error "KVM_SPI_DIV must be 128 or 256"
#endif
static kvm_controller_t app;

static bool output_enable_n(void *p, bool high)
{
    (void)p;
    if (!high && (!usb_online())) {
        pa_write(OE_N, true);
        return false;
    }
    pa_write(OE_N, high);
    return true;
}

static bool choose(void *p, bool host2)
{
    (void)p;
    if (!usb_online()) return false;
    pa_write(SELECT, host2);
    return true;
}

/* Every potentially long synchronous path calls this pump. It never calls
 * the command dispatcher recursively. */
static void pump(void)
{
    usb_poll(true); /* J1 is the only source of logic power */
}

static void delay_us(void *p, uint32_t us)
{
    (void)p;
    uint32_t start = ticks();
    do { pump(); } while (elapsed(start) < us * TICKS_US);
}

static void spi_master_init(void)
{
    spi_reset();
    SPI1->CTLR1 = SPI_CTLR1_SSM | SPI_CTLR1_SSI | SPI_CTLR1_MSTR |
                  KVM_SPI_BAUD_BITS; /* 48 MHz / KVM_SPI_DIV */
    SPI1->CTLR1 |= SPI_CTLR1_SPE;
}

static bool wait_spi(uint16_t mask, uint16_t expected)
{
    uint32_t start = ticks();
    while ((SPI1->STATR & mask) != expected) {
        if (elapsed(start) > 150 * TICKS_US) return false;
        pump();
    }
    return !(SPI1->STATR & (SPI_STATR_MODF | SPI_STATR_OVR));
}

static bool spi_frame(const uint8_t *tx, uint8_t *rx, unsigned len)
{
    bool ok = false;
    if ((!tx || (tx[2] != KVM_SPI_RELEASE && tx[2] != KVM_SPI_POLL)) && !usb_online())
        return false;
    pa_write(NSS, false);
    delay_us(NULL, 5);
    for (unsigned i = 0; i < len; ++i) {
        if (!wait_spi(SPI_STATR_TXE, SPI_STATR_TXE)) goto done;
        SPI1->DATAR = tx?tx[i]:0;
        if (!wait_spi(SPI_STATR_RXNE, SPI_STATR_RXNE)) goto done;
        rx[i] = (uint8_t)SPI1->DATAR;
    }
    ok = wait_spi(SPI_STATR_BSY, 0);
done:
    delay_us(NULL, 5);
    pa_write(NSS, true);
    if (!ok) spi_master_init();
    delay_us(NULL, KVM_SPI_GAP_US); /* includes POLL -> next command turn-around */
    return ok;
}
static bool spi_transfer(void *p, const uint8_t *tx, uint8_t *rx)
{
    (void)p;
    return spi_frame(tx,rx,KVM_SPI_SIZE);
}

static void scl(void *p, bool released)
{
    (void)p;
    pa_mode(SCL, released ? IN_FLOAT : OUT_PP);
}

static void sda(void *p, bool released)
{
    (void)p;
    pa_mode(SDA, released ? IN_FLOAT : OUT_PP);
}

static bool read_scl(void *p) { (void)p; return pa_read(SCL); }
static bool read_sda(void *p) { (void)p; return pa_read(SDA); }

static bool oled(void *p, uint8_t address, const uint8_t *bytes, size_t n)
{
    const kvm_i2c_gpio_t bus = {
        .context = p, .scl = scl, .sda = sda, .read_scl = read_scl,
        .read_sda = read_sda, .delay_us = delay_us
    };
    return kvm_i2c_gpio_write(&bus, address, bytes, n);
}

#ifdef KVM_SINGLE_UPDATE
static bool rom_pending;
static uint32_t rom_started;
static uint8_t update_seq;
static uint8_t update_exchange(uint8_t op,const uint8_t *data,uint8_t *out,unsigned attempts)
{
    uint8_t a[12], tx[12], poll[12];
    kvm_spi_pack(poll,KVM_SPI_REQ,0,KVM_SPI_POLL,NULL);
    /* Select a sequence fresh relative to the peer's last response. */
    if (!spi_transfer(NULL,poll,a) || !kvm_spi_valid(a,sizeof a,KVM_SPI_ACK))
        return KVM_CTRL_SPI_UNKNOWN;
    if (++update_seq==a[1]) ++update_seq;
    kvm_spi_pack(tx,KVM_SPI_REQ,update_seq,op,data);
    (void)spi_transfer(NULL,tx,a);
    for (unsigned i=0;i<attempts && usb_online();++i) {
        delay_us(NULL,1000);
        if (!spi_transfer(NULL,poll,a) || !kvm_spi_valid(a,sizeof a,KVM_SPI_ACK) ||
            a[1]!=update_seq || a[2]==KVM_SPI_NO_ACK || a[2]==KVM_SPI_BUSY) continue;
        if (a[2]!=KVM_SPI_OK) return KVM_CTRL_HID_REJECTED;
        if (out) memcpy(out,a+3,8);
        return KVM_CTRL_OK;
    }
    return KVM_CTRL_SPI_UNKNOWN;
}
static uint8_t update_spi(uint8_t op,const uint8_t *data)
{
    return update_exchange(op,data,NULL,120);
}
#ifdef KVM_MSC
static bool disk_blocked;
static uint8_t disk_cache[KVM_DISK_FRAME];
static uint16_t disk_base=UINT16_MAX;
static void disk_params(uint8_t p[8],uint16_t offset)
{
    const uint32_t id=DISK_ID;
    p[0]=(uint8_t)offset; p[1]=(uint8_t)(offset>>8);
    p[2]=(uint8_t)id; p[3]=(uint8_t)(id>>8);
    p[4]=(uint8_t)(id>>16); p[5]=(uint8_t)(id>>24);
    p[6]=(uint8_t)DISK_REMOTE_BYTES; p[7]=(uint8_t)(DISK_REMOTE_BYTES>>8);
}
static uint8_t disk_peer8(uint32_t at,uint8_t *out)
{
    uint8_t data[8];
    disk_params(data,(uint16_t)at);
    /* Disk reads do not need the extra maintenance pre-poll and wait when
     * the peer's reply is already ready after the normal SPI gap. If not,
     * repeat using the conservative exchange; U1's checks are unchanged. */
    if (!usb_online()) return KVM_CTRL_SPI_UNKNOWN;
    const uint8_t fast=kvm_disk_fast_read(spi_transfer,++update_seq,data,out);
    if (fast!=KVM_SPI_NO_ACK)
        return fast==KVM_SPI_OK?KVM_CTRL_OK:KVM_CTRL_HID_REJECTED;
    return update_exchange(KVM_SPI_DISK_READ,data,out,4);
}
static bool disk_peer_block(uint16_t at,uint8_t *out)
{
    const uint16_t base=at&~(KVM_DISK_CHUNK-1u);
    if (disk_base!=base) {
        disk_base=UINT16_MAX;
        uint8_t req[KVM_SPI_SIZE], prior[KVM_SPI_SIZE], data[8];
        disk_params(data,base);
        for (unsigned i=0;i<2 && usb_online();++i) {
            kvm_spi_pack(req,KVM_SPI_REQ,++update_seq,KVM_SPI_DISK_BLOCK,data);
            if (!spi_frame(req,prior,sizeof req)) continue;
            /* U1 prepares a CRC32 for the complete block before arming DMA. */
            delay_us(NULL,500);
            kvm_spi_pack(req,KVM_SPI_REQ,update_seq,KVM_SPI_DISK_CLOCK,NULL);
            if (!spi_frame(req,prior,sizeof req)) continue;
            const bool ready=kvm_spi_valid(prior,sizeof prior,KVM_SPI_ACK) &&
                             prior[1]==update_seq && prior[2]==KVM_SPI_OK;
            if (spi_frame(NULL,disk_cache,sizeof disk_cache) && ready &&
                disk_cache[0]==KVM_DISK_MARKER && disk_cache[1]==update_seq &&
                up_u16(disk_cache+2)==base &&
                kvm_disk_crc32(disk_cache)==up_u32(disk_cache+KVM_DISK_BODY)) {
                disk_base=base;
                break;
            }
        }
        if (disk_base==UINT16_MAX || !usb_online()) return false;
    }
    memcpy(out,disk_cache+KVM_DISK_HEADER+(at-base),8);
    return true;
}
static bool disk_read8(uint32_t at,uint8_t *out)
{
    if (disk_blocked||(at&7u)||at>=DISK_SECTORS*512u) return false;
    const uint32_t overlay=(DISK_SECTORS-DISK_LAUNCH_SECTORS)*512u;
    if (at>=DISK_LOCAL_BYTES && at<overlay) return disk_peer_block((uint16_t)(at-DISK_LOCAL_BYTES),out);
    /* Before offering any local sector, prove its companion shard is published
     * and matches this build. The disk is unavailable after interrupted update. */
    if (!(at&511u) && disk_peer8(0,out)!=KVM_CTRL_OK) return false;
    const uint32_t addr=at>=overlay ? DISK_LAUNCH_ADDR+at-overlay : DISK_U2_ADDR+at;
    memcpy(out,(const void *)(uintptr_t)(DISK_FLASH_BASE+addr),8);
    return true;
}
#endif
static uint8_t update_cmd(void *unused,uint8_t op,const uint8_t *p,size_t n)
{
    (void)unused;
    static const uint8_t guard[]={'K','V','M',1};
    uint8_t data[8]={0};
    if (rom_pending || !usb_online()) return KVM_CTRL_BUSY;
#ifdef KVM_MSC
    disk_base=UINT16_MAX;
    if (op>=UP_DISK_BEGIN && op<=UP_DISK_ABORT && app.route!=0) return KVM_CTRL_BUSY;
#endif
    switch (op) {
    case UP_ROM:
        if (n!=sizeof guard || memcmp(p,guard,n)) return KVM_CTRL_INVALID;
        if (!(FLASH->STATR&FLASH_STATR_BOOT_AVA)) return KVM_CTRL_UNSUPPORTED;
        kvm_controller_route_lost(&app);
        rom_pending=true;
        rom_started=board_ms();
        return KVM_CTRL_OK;
    case UP_BEGIN:
        if (n!=8) return KVM_CTRL_INVALID;
        memcpy(data,p,8);
        break;
    case UP_VERIFY:
        if (n!=6) return KVM_CTRL_INVALID;
        memcpy(data,p,6);
        break;
    case UP_COMMIT: case UP_ABORT: case UP_VERSION:
        if (n) return KVM_CTRL_INVALID;
        if (op==UP_VERSION) data[0]=1;
        break;
#ifdef KVM_MSC
    case UP_DISK_PEER:
        return n ? KVM_CTRL_INVALID : disk_peer8(0,data);
    case UP_DISK_EXPECT:
        return n==6 && up_u16(p)==DISK_REMOTE_BYTES && up_u32(p+2)==DISK_ID ?
            KVM_CTRL_OK : KVM_CTRL_HID_REJECTED;
    case UP_DISK_VERSION:
        if (n) return KVM_CTRL_INVALID;
        data[0]=1;
        break;
    case UP_DISK_BEGIN:
        if (n!=8 || p[6]!=0x44 || p[7]!=1 || !up_u16(p) ||
            up_u16(p)>UP_DISK_LIMIT || up_u16(p)%UP_PAGE) return KVM_CTRL_INVALID;
        disk_blocked=true;
        memcpy(data,p,8);
        break;
    case UP_DISK_COMMIT: case UP_DISK_ABORT:
        if (n) return KVM_CTRL_INVALID;
        break;
    case UP_DISK_VERIFY: {
        if (n!=6) return KVM_CTRL_INVALID;
        memcpy(data,p,6);
        const uint8_t status=update_spi(op,data);
        if (status==KVM_CTRL_OK) disk_blocked=false;
        return status;
    }
    case UP_DISK_DATA:
#endif
    case UP_DATA: {
        if (n<6 || n>58 || (n-2)%4) return KVM_CTRL_INVALID;
        const unsigned base=up_u16(p);
        const unsigned limit=op==UP_DISK_DATA?UP_DISK_LIMIT:UP_WIRE_LIMIT;
        if (base%4 || base+n-2>limit) return KVM_CTRL_INVALID;
        for (unsigned i=0;i<n-2;i+=4) {
            data[0]=(uint8_t)(base+i); data[1]=(uint8_t)((base+i)>>8);
            memcpy(data+2,p+2+i,4);
            uint8_t result=update_spi(op,data);
            if (result!=KVM_CTRL_OK) return result;
        }
        return KVM_CTRL_OK;
    }
    default: return KVM_CTRL_INVALID;
    }
    return update_spi(op,data);
}
#endif

void board_start(void)
{
    pa_write(OE_N, true); /* preload before drive: reset state disconnected */
    pa_mode(OE_N, OUT_PP);
    pa_write(SELECT, false);
    pa_mode(SELECT, OUT_PP);
    pa_write(NSS, true);
    pa_mode(NSS, OUT_PP);
    pa_mode(SCK, AF_PP);
    pa_mode(MISO, IN_FLOAT);
    pa_mode(MOSI, AF_PP);
    spi_master_init();
    pa_mode(SCL, IN_FLOAT);
    pa_mode(SDA, IN_FLOAT);
    pa_write(SCL, false); /* latch stays low; external pull-ups source highs */
    pa_write(SDA, false);
    const kvm_controller_io_t io = {
        .spi = spi_transfer, .delay_us = delay_us, .i2c = oled,
        .oe = output_enable_n, .select = choose, .oled_addr = KVM_OLED_ADDR,
#ifdef KVM_SINGLE_UPDATE
        .maintenance = update_cmd,
#endif
        .switch_carries_hid = false /* J5 is the external USB-A peripheral */
    };
    kvm_controller_init(&app, &io);
    usb_init();
    delay_us(NULL, 200);
}

void board_run(void)
{
    pump();
#ifdef KVM_MSC
    if (!usb_online()) disk_base=UINT16_MAX;
#endif
    usb_controller_service(&app, board_ms());
#ifdef KVM_SINGLE_UPDATE
    if (!rom_pending)
#endif
        kvm_controller_oled_idle(&app, board_ms());
#ifdef KVM_MSC
    if (!rom_pending) usb_disk_service(disk_read8);
#endif
#ifdef KVM_SINGLE_UPDATE
    if (rom_pending && usb_controller_idle() && usb_online() &&
        (uint32_t)(board_ms()-rom_started)>=50) {
        rom_pending=false;
        if (up_wch_rom_select()) {
            usb_poll(false);
            /* Keep D+ detached long enough for the host to distinguish ROM
             * enumeration from the existing HID, without pumping attach. */
            const uint32_t start=ticks();
            while (elapsed(start)<50000u*TICKS_US) {}
            NVIC_SystemReset();
        }
    } else if (rom_pending && (uint32_t)(board_ms()-rom_started)>=3000) {
        rom_pending=false;
    }
#endif
}
