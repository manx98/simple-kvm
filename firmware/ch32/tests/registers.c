/* Register-backed native tests. Run the same driver/board code as the
 * targets, replacing the MMIO addresses but not the USB packet handlers. */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <ch32x035.h>
#include <ch32x035_usb.h>
static USBFSD_TypeDef sie;
static GPIO_TypeDef port_a, port_b, port_c;
static AFIO_TypeDef af;
static SPI_TypeDef spi;
static RCC_TypeDef rcc;
static SysTick_Type timer;
#if KVM_U1
static EXTI_TypeDef exti;
static DMA_TypeDef dma;
static DMA_Channel_TypeDef dma2, dma3;
#endif
#undef USBFSD
#undef GPIOA
#undef GPIOB
#undef GPIOC
#undef AFIO
#undef SPI1
#undef RCC
#undef SysTick
#undef EXTI
#undef DMA1
#undef DMA1_Channel2
#undef DMA1_Channel3
#define USBFSD (&sie)
#define GPIOA (&port_a)
#define GPIOB (&port_b)
#define GPIOC (&port_c)
#define AFIO (&af)
#define SPI1 (&spi)
#define RCC (&rcc)
#define SysTick fake_tick()
#define EXTI (&exti)
#define DMA1 (&dma)
#define DMA1_Channel2 (&dma2)
#define DMA1_Channel3 (&dma3)
#define KVM_TEST_MMIO 1
static SysTick_Type *fake_tick(void) { timer.CNT += 48; return &timer; }

#include "../usbfs.c"
const usb_identity_t identity = {0x1234,0x5678}; /* test process only */
uint32_t board_ms(void) { return timer.CNT / 48000; }
#if KVM_U1
static bool rise_after_nss_sample;
static void nss_after_sample(void)
{
    if (!rise_after_nss_sample) return;
    rise_after_nss_sample=false;
    port_a.INDR |= 1u << 4;
    exti.INTFR |= 1u << 4;
}
#define KVM_TEST_NSS_AFTER_SAMPLE() nss_after_sample()
#include "../u1.c"
#ifdef KVM_MSC
static uint8_t mock_flash[U1_FLASH_SIZE];
static const uint8_t *fake_read(uint32_t addr) { return mock_flash+addr; }
static bool fake_write(uint32_t addr,const uint8_t *data)
{ memcpy(mock_flash+addr,data,UP_PAGE); return true; }
static bool fake_erase(uint32_t addr)
{ memset(mock_flash+addr,0xff,UP_PAGE); return true; }
const up_flash up_board_flash={fake_read,fake_write,fake_erase};
#endif
#else
#include "../u2.c"
#endif

static void event(unsigned flags, unsigned token_code, unsigned size)
{
    sie.INT_FG = flags;
    sie.INT_ST = token_code;
    sie.RX_LEN = size;
    board_run();
    assert(!sie.INT_FG);
}

static void transaction(unsigned token_code, unsigned size)
{
    event(USBFS_UIF_TRANSFER, token_code, size);
}

static void request(unsigned ty, unsigned op, unsigned value, unsigned index, unsigned n)
{
    const uint8_t raw[] = {ty,op,value,value>>8,index,index>>8,n,n>>8};
    memcpy(ep0, raw, 8);
    /* Hardware exhibited 0xbd in INT_ST and stale RX_LEN with SETUP data. */
    transaction(USBFS_SETUP_ACT | USBFS_UIS_TOKEN_SETUP | 0x0d, 16);
}

static void done(void) { transaction(USBFS_UIS_TOKEN_IN, 0); }
static void output(unsigned len) { transaction(USBFS_UIS_TOKEN_OUT | USBFS_UIS_TOG_OK, len); }

static void finish_read(void)
{
    assert(dev.phase == DATA_IN);
    done();
    assert(dev.phase == STATUS_OUT);
    output(0);
    assert(dev.phase == IDLE);
}

static void enumerate(void)
{
    assert(!usb_online());
    request(0x80, 6, 0x100, 0, 8);
    assert(sie.UEP0_TX_LEN == 8 && ep0[0] == 18 && ep0[7] == 64);
    finish_read();
    request(0, 5, 7, 0, 0);
    assert(dev.phase == STATUS_IN && !sie.DEV_ADDR);
    done();
    assert(sie.DEV_ADDR == 7);
    request(0x80, 6, 0x100, 0, 18);
    assert(ep0[8] == 0x34 && ep0[9] == 0x12 && ep0[10] == 0x78 && ep0[11] == 0x56);
    finish_read();
    request(0x80, 6, 0x200, 0, 255);
    assert(sie.UEP0_TX_LEN == (KVM_U1 ? 64 : 41));
    assert(ep0[4] == INTERFACES && ep0[7] == (KVM_U1 ? 0xc0 : 0x80));
    assert(ep0[8] == (KVM_U1 ? 0 : 50));
    assert(ep0[29] == 0x81 && ep0[KVM_U1 ? 54 : 36] == SECOND_EP);
    if (KVM_U1) {
        done();
        assert(sie.UEP0_TX_LEN == 20 && ep0[15] == 0x83 && ep0[17] == 6);
    }
    finish_read();
    request(0,9,1,0,0);
    assert(!usb_online());
    done();
    assert(usb_online());
    request(0x80,0,0,0,2);
    assert(ep0[0] == KVM_U1 && ep0[1] == 0);
    finish_read();
    for (int i = 0; i < INTERFACES; ++i) {
        request(0x81,6,0x2100,i,9);
        unsigned n = ep0[7];
        assert(sie.UEP0_TX_LEN == 9 && n > 0 && n <= 64);
        finish_read();
        request(0x81,6,0x2200,i,500);
        assert(sie.UEP0_TX_LEN == n);
        finish_read();
    }
    request(0x81,6,0x2200,INTERFACES,255);
    assert(dev.phase == STALLED);
    request(2,3,0,0x81,0); done();
    assert((sie.UEP1_CTRL_H & USBFS_UEP_T_RES_MASK) == USBFS_UEP_T_RES_STALL);
    request(0x82,0,0,0x81,2);
    assert(ep0[0] == 1); finish_read();
    request(2,1,0,0x81,0); done();
    assert(!dev.halt[1] && !(sie.UEP1_CTRL_H & T_ONE));
}

#if KVM_U1
static void test_io(void)
{
    request(0x21,9,0x200,0,1);
    assert(dev.phase == DATA_OUT);
    ep0[0] = 0xe7;
    output(1);
    assert(!target.leds); done();
    assert(target.leds == 7);
    request(0x21,11,0,1,0); done();
    assert(target.protocol[1] == KVM_HID_BOOT);
    port_a.INDR |= BIT_AT(NSS);
    exti.INTFR = 0;
    assert(armed && dma2.CNTR == 13 && dma3.CNTR == 12);
    uint8_t motion[8] = {1,2,3,4};
    kvm_spi_pack(rx, KVM_SPI_REQ, 9, KVM_SPI_MOUSE, motion);
    dma2.CNTR = 1; dma3.CNTR = 0;
    port_a.INDR &= ~BIT_AT(NSS);
    board_run();
    assert(!dev.busy[2]); /* no early commit, even when DMA is done */
    port_a.INDR |= BIT_AT(NSS); exti.INTFR = BIT_AT(NSS);
    board_run();
    assert(dev.busy[2] && !memcmp(ep2, motion, 3) && sie.UEP2_TX_LEN == 3);
    assert(tx[1] == 9 && tx[2] == KVM_SPI_OK);
    exti.INTFR = 0;
    transaction(USBFS_UIS_TOKEN_IN | 2, 0);
    assert(!dev.busy[2]);
    const unsigned prior_count=spi_diag.dma_count, prior_dma=spi_diag.dma_error, prior_packet=spi_diag.invalid_packet;
    for (unsigned i = 0; i < 4; ++i) {
        kvm_spi_pack(rx, KVM_SPI_REQ, 10, KVM_SPI_MOUSE, motion);
        dma2.CNTR = i < 3 ? i : 1;
        dma3.CNTR = 0;
        if (i == 1) rx[11] ^= 1;
        dma.INTFR = i == 3 ? DMA_TEIF2 : 0;
        exti.INTFR = BIT_AT(NSS);
        board_run();
        assert(!dev.busy[2] && tx[1] == 9);
    }
    assert(spi_diag.dma_count-prior_count==2 && spi_diag.dma_error-prior_dma==1 && spi_diag.invalid_packet-prior_packet==1);
    assert(spi_diag.last_rx_count==1 && spi_diag.last_tx_count==0);
    dma.INTFR = 0;
    exti.INTFR = 0;
    /* Model the physical edge arriving just after the software snapshots
     * low. RX is already complete; the next pass must process the frame. */
    kvm_spi_pack(rx, KVM_SPI_REQ, 11, KVM_SPI_MOUSE, motion);
    dma2.CNTR=1; dma3.CNTR=0;
    port_a.INDR &= ~BIT_AT(NSS);
    const unsigned overlap=spi_diag.nss_overlap;
    rise_after_nss_sample=true;
    board_run();
    assert(armed && tx[1]==9 && spi_diag.nss_overlap==overlap);
    board_run();
    assert(armed && tx[1]==11 && spi_diag.nss_overlap==overlap);
    /* A new physical low with an already-pending rise is still rejected. */
    port_a.INDR &= ~BIT_AT(NSS);
    exti.INTFR=BIT_AT(NSS);
    board_run();
    assert(!armed && spi_diag.nss_overlap==overlap+1);
    const uint8_t absolute[8]={1,0xab,0x12,0xff,0x7f,0xff};
    kvm_spi_pack(rx, KVM_SPI_REQ, 12, KVM_SPI_MOUSE_ABS, absolute);
    kvm_hid_spi_receive(&target,rx,12,board_ms());
    assert(dev.busy[3] && sie.UEP3_TX_LEN == 6 && !memcmp(ep3, absolute, 6));
    transaction(USBFS_UIS_TOKEN_IN | 3, 0);
    assert(!dev.busy[3] && (sie.UEP3_CTRL_H & T_ONE));
    (void)port_b;
}
#ifdef KVM_MSC
static void complete_spi(unsigned rx_left)
{
    dma2.CNTR=rx_left; dma3.CNTR=0;
    exti.INTFR=BIT_AT(NSS);
    board_run();
}
static void test_block(void)
{
    uint8_t image[DISK_REMOTE_BYTES], request[8]={128,0,0,0,0,0,0,1};
    for (unsigned i=0;i<sizeof image;++i) image[i]=(uint8_t)(i*7u);
    uint32_t crc=up_crc32(image,sizeof image);
    for (unsigned i=0;i<4;++i) request[2+i]=(uint8_t)(crc>>(8*i));
    port_a.INDR |= BIT_AT(NSS);
    exti.INTFR=0;
    board_run();
    assert(armed && dma2.CNTR==KVM_SPI_SIZE+1);
    kvm_spi_pack(rx,KVM_SPI_REQ,14,KVM_SPI_DISK_BLOCK,request);
    complete_spi(1);
    assert(!disk_block_reply && tx[2]==KVM_SPI_INVALID);
    up_receive writer={0};
    assert(up_disk_begin(&writer,&up_board_flash,sizeof image,crc));
    for (unsigned i=0;i<sizeof image;i+=4)
        assert(up_data(&writer,&up_board_flash,i,image+i));
    assert(up_commit(&writer,&up_board_flash));
    kvm_spi_pack(rx,KVM_SPI_REQ,15,KVM_SPI_DISK_BLOCK,request);
    complete_spi(1);
    assert(disk_ready && !disk_block_reply && tx[2]==KVM_SPI_OK);
    kvm_spi_pack(rx,KVM_SPI_REQ,15,KVM_SPI_DISK_CLOCK,NULL);
    complete_spi(1);
    assert(disk_block_reply && dma3.CNTR==KVM_DISK_FRAME && dma2.CNTR==KVM_DISK_FRAME+1);
    assert(disk_reply[0]==KVM_DISK_MARKER && disk_reply[1]==15 && up_u16(disk_reply+2)==128);
    assert(!memcmp(disk_reply+KVM_DISK_HEADER,image+128,KVM_DISK_CHUNK));
    assert(up_u32(disk_reply+KVM_DISK_BODY)==up_crc32(disk_reply,KVM_DISK_BODY));
    complete_spi(1);
    assert(!disk_block_reply && dma3.CNTR==KVM_SPI_SIZE);
    kvm_spi_pack(rx,KVM_SPI_REQ,16,KVM_SPI_DISK_BLOCK,request);
    complete_spi(1);
    kvm_spi_pack(rx,KVM_SPI_REQ,16,KVM_SPI_DISK_CLOCK,NULL);
    complete_spi(1);
    assert(disk_block_reply);
    const unsigned invalid=spi_diag.dma_count;
    complete_spi(3); /* incomplete burst must not affect the next request */
    assert(!disk_block_reply && spi_diag.dma_count==invalid+1 && dma3.CNTR==KVM_SPI_SIZE);
    request[1]=1; /* beyond the published shard */
    kvm_spi_pack(rx,KVM_SPI_REQ,17,KVM_SPI_DISK_BLOCK,request);
    complete_spi(1);
    assert(!disk_block_reply && tx[2]==KVM_SPI_INVALID);
    exti.INTFR=0;
    puts("U1 disk block: publication, bounds, framing, CRC, and DMA rearm passed");
}
#endif
#else
static void switch_request(uint8_t *dst, uint8_t seq, uint8_t route)
{
    memset(dst, 0, 64);
    dst[0]=0xa5; dst[1]=seq; dst[2]=KVM_CTRL_SWITCH; dst[3]=1; dst[4]=route;
    dst[63]=kvm_spi_crc8(dst,63);
}

static void reply_done(void)
{
    assert(dev.busy[1] && box.occupied && (sie.UEP2_CTRL_H & R_NAK));
    assert(ep1[63] == kvm_spi_crc8(ep1,63));
    transaction(USBFS_UIS_TOKEN_IN | 1, 0);
    assert(!box.occupied && !dev.busy[1] && !(sie.UEP2_CTRL_H & R_NAK));
}

static void test_io(void)
{
    assert(!app.io.switch_carries_hid && !app.route);
    assert(app.io.oe(NULL, true) && port_a.BSHR == BIT_AT(OE_N));
    assert(((port_a.CFGHR >> 8) & 0xff) == 0x44);
    assert(!app.io.i2c(NULL, 0x3c, (const uint8_t[]){0,0xae}, 2));
    transaction(USBFS_UIS_TOKEN_OUT | USBFS_UIS_TOG_OK | 2, 63);
    assert(!box.occupied && !dev.busy[1]);
    port_a.INDR = 0; /* U2 PA2/PA3 are NC */
    switch_request(ep2,1,1);
    transaction(USBFS_UIS_TOKEN_OUT | USBFS_UIS_TOG_OK | 2, 64);
    assert(ep1[2] == KVM_CTRL_OK && app.route == 1); /* PB1 left NC */
    request(0x21,9,0x200,0,64);
    assert(dev.phase == STALLED);
    reply_done();
    request(0x21,9,0x200,0,64);
    assert(dev.phase == DATA_OUT && (sie.UEP2_CTRL_H & R_NAK));
    switch_request(ep0,2,1);
    output(64);
    assert(app.route == 1 && !dev.busy[1]);
    done();
    assert(app.route == 1 && ep1[2] == 0 && ep1[6] == 1);
    reply_done();
    request(0xa1,1,0x100,0,65);
    assert(sie.UEP0_TX_LEN == 64 && ep0[1] == 2);
    done(); assert(dev.phase == ZERO_IN && !sie.UEP0_TX_LEN);
    done(); output(0);
    port_b.INDR = BIT_AT(1); board_run();
    assert(app.route == 1); /* PB1 is NC and toggling it has no effect */
    switch_request(ep2,3,2);
    transaction(USBFS_UIS_TOKEN_OUT | USBFS_UIS_TOG_OK | 2, 64);
    assert(app.route == 2 && ep1[2] == KVM_CTRL_OK); reply_done();
    port_a.INDR |= BIT_AT(2) | BIT_AT(3); port_b.INDR=0; board_run();
    assert(app.route == 2); /* NC pins do not affect selection */
    switch_request(ep2,4,0);
    transaction(USBFS_UIS_TOKEN_OUT | USBFS_UIS_TOG_OK | 2, 64);
    assert(!app.route && ep1[2] == KVM_CTRL_OK && port_a.BSHR == BIT_AT(OE_N)); reply_done();
    request(0x21,9,0x200,0,64);
    output(63); assert(dev.phase == STALLED && !box.occupied);
    uint8_t blank[12] = {0};
    assert(!spi_transfer(NULL,blank,blank)); /* bounded wait with no TXE */
}
#endif

int main(void)
{
    board_start();
#if KVM_U1
    port_a.INDR = BIT_AT(NSS);
#endif
    board_run();
    assert(dev.attached && (af.CTLR & AFIO_CTLR_UDP_PUE));
    event(USBFS_UIF_BUS_RST,0,0);
    enumerate();
    test_io();
#if defined(KVM_MSC) && KVM_U1
    test_block();
#endif
    sie.MIS_ST = USBFS_UMS_SUSPEND;
    event(USBFS_UIF_SUSPEND,0,0);
    assert(!usb_online() && dev.configured == 1);
    sie.MIS_ST = 0;
    event(USBFS_UIF_SUSPEND,0,0);
    assert(usb_online());
    board_run();
#if KVM_U1
    assert(dev.busy[1] && dev.busy[2] && ep2[0] == 0);
    port_a.INDR |= BIT_AT(2); /* PA2 is NC and does not control the pull-up. */
    board_run();
    assert(dev.attached && target.configured && (af.CTLR & AFIO_CTLR_UDP_PUE));
    event(USBFS_UIF_BUS_RST,0,0);
    assert(dev.attached && !target.configured);
#else
    switch_request(ep2,5,1);
    transaction(USBFS_UIS_TOKEN_OUT | USBFS_UIS_TOG_OK | 2, 64);
    assert(dev.busy[1]);
    event(USBFS_UIF_BUS_RST | USBFS_UIF_TRANSFER,0x21,0);
    assert(!box.occupied && !dev.busy[1] && queue.state == KVM_USB_FREE && app.route == 1);
#endif
    assert(!usb_online() && !sie.DEV_ADDR);
    puts(KVM_U1 ? "U1 self-powered USBFS + NSS/DMA register simulation passed" :
                  "U2 USBFS + queue + interlocks + timeout simulation passed");
    return 0;
}
