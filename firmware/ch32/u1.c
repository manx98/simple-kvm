/* U1: J2 USB HID, SPI1 mode 0 slave. RX/TX DMA own the frame until NSS
 * rises. Wait for a new high level after a bus reset or incomplete frame. */
#include "usbfs.h"
/* Volatile read-only-to-debugger RAM counters; no USB/SPI protocol change. */
#if defined(KVM_SPI_DIAGNOSTICS) || defined(KVM_TEST_MMIO)
static volatile struct {
    uint32_t frame_edges, dma_count, dma_error, spi_error, invalid_packet;
    uint32_t nss_overlap, nss_timeout, poll, upgrade_ack, usb_rearm;
    uint32_t last_spi_status, last_rx_count, last_tx_count;
} spi_diag;
#define DIAG(field) (++spi_diag.field)
#else
#define DIAG(field) ((void)0)
#endif
#ifdef KVM_SINGLE_UPDATE
#include "../update/update.h"
#ifdef KVM_MSC
#include "../msc/disk.h"
_Static_assert(DISK_U1_ADDR==UP_FREE && DISK_U1_ADDR+DISK_REMOTE_BYTES<=UP_DISK_RECORD,"U1 disk overlaps partitions");
static _Alignas(4) uint8_t tx[KVM_SPI_SIZE], rx[KVM_DISK_FRAME+1];
static _Alignas(4) uint8_t disk_reply[KVM_DISK_FRAME];
static bool disk_block_reply, disk_ready;
#endif
static up_receive updater;
static uint32_t commit_ms;
static uint8_t upgrade_ack[KVM_SPI_SIZE], upgrade_last[KVM_SPI_SIZE];
static bool upgrade_reply;
static void handle_frame(const uint8_t *frame, uint32_t now)
{
    if (!kvm_spi_valid(frame,KVM_SPI_SIZE,KVM_SPI_REQ)) {
        DIAG(invalid_packet);
        return;
    }
    unsigned op=frame[2];
    if (op==KVM_SPI_POLL) { DIAG(poll); return; }
#ifdef KVM_MSC
    if (op==KVM_SPI_DISK_CLOCK) {
        disk_block_reply=disk_ready && frame[1]==disk_reply[1];
        disk_ready=false;
        return;
    }
    disk_ready=false;
#endif
    if (op<UP_BEGIN) {
        if (!updater.committed && (!updater.active
#ifdef KVM_MSC
            || updater.disk
#endif
        )) {
            upgrade_reply=false;
            kvm_hid_spi_receive(&target,frame,KVM_SPI_SIZE,now);
            return;
        }
        kvm_spi_pack(upgrade_ack,KVM_SPI_ACK,frame[1],KVM_SPI_BUSY,NULL);
        upgrade_reply=true;
        return;
    }
    const uint8_t *p=frame+3;
#ifdef KVM_MSC
    if (op==KVM_SPI_DISK_READ || op==KVM_SPI_DISK_BLOCK) {
        const uint32_t at=up_u16(p);
        const uint16_t n=up_u16(p+6);
        const unsigned size=op==KVM_SPI_DISK_BLOCK?KVM_DISK_CHUNK:8;
        const bool allow=!updater.active&&!updater.committed && !(at&(size-1)) &&
            at+size<=n && up_disk_valid(&up_board_flash,n,up_u32(p+2));
        const uint8_t *bytes=allow?up_board_flash.read(DISK_U1_ADDR+at):NULL;
        if (allow && op==KVM_SPI_DISK_BLOCK) {
            disk_reply[0]=KVM_DISK_MARKER; disk_reply[1]=frame[1]; disk_reply[2]=p[0]; disk_reply[3]=p[1];
            memcpy(disk_reply+KVM_DISK_HEADER,bytes,KVM_DISK_CHUNK);
            uint32_t crc=kvm_disk_crc32(disk_reply);
            for (unsigned i=0;i<4;++i) { disk_reply[KVM_DISK_BODY+i]=(uint8_t)crc; crc>>=8; }
            kvm_spi_pack(upgrade_ack,KVM_SPI_ACK,frame[1],KVM_SPI_OK,NULL);
            upgrade_reply=disk_ready=true;
            return;
        }
        kvm_spi_pack(upgrade_ack,KVM_SPI_ACK,frame[1],allow?KVM_SPI_OK:KVM_SPI_INVALID,bytes);
        upgrade_reply=true;return;
    }
#endif
    bool ok=false;
    if (!memcmp(upgrade_last,frame,KVM_SPI_SIZE)) ok=true;
#ifdef KVM_MSC
    else if (op==UP_DISK_VERSION) ok=p[0]==1;
    else if (op==UP_DISK_BEGIN) ok=p[6]==0x44 && p[7]==1 &&
        up_disk_begin(&updater,&up_board_flash,up_u16(p),up_u32(p+2));
    else if (op==UP_DISK_DATA) ok=updater.disk &&
        up_data(&updater,&up_board_flash,up_u16(p),p+2);
    else if (op==UP_DISK_COMMIT) ok=updater.disk && up_commit(&updater,&up_board_flash);
    else if (op==UP_DISK_VERIFY) ok=!updater.active && !updater.committed &&
        up_disk_verify(&up_board_flash,up_u16(p),up_u32(p+2));
    else if (op==UP_DISK_ABORT && updater.disk && !updater.committed) {updater.active=false;ok=true;}
    else if (updater.disk && (op==UP_DATA||op==UP_COMMIT||op==UP_ABORT)) ok=false;
#endif
    else if (op==UP_VERSION) ok=p[0]==1;
    else if (op==UP_BEGIN) ok=p[6]==0x4b && p[7]==U1_LAYOUT_VERSION &&
                              up_begin(&updater,&up_board_flash,up_u16(p),up_u32(p+2));
    else if (op==UP_DATA) ok=up_data(&updater,&up_board_flash,up_u16(p),p+2);
    else if (op==UP_COMMIT) {
        ok=up_commit(&updater,&up_board_flash);
        if (ok) commit_ms=now;
    } else if (op==UP_VERIFY) ok=!updater.committed && up_verify(&up_board_flash,up_u16(p),up_u32(p+2));
    else if (op==UP_ABORT && !updater.committed) { updater.active=false; ok=true; }
    if (ok) memcpy(upgrade_last,frame,KVM_SPI_SIZE);
    DIAG(upgrade_ack);
    kvm_spi_pack(upgrade_ack,KVM_SPI_ACK,frame[1],ok?KVM_SPI_OK:KVM_SPI_INVALID,NULL);
    upgrade_reply=true;
}
#endif

#ifndef KVM_MSC
static _Alignas(4) uint8_t tx[KVM_SPI_SIZE], rx[KVM_SPI_SIZE + 1];
#endif
static bool armed, seen_low;
static uint32_t low_since;

#ifdef KVM_SPI_EDGE_TRACE
/* ISR owns the trace; the debugger reads it with the hart halted.
 * Keep a bounded history of early rises and a histogram of all rises. */
enum { EDGE_HISTORY = 32, EDGE_RX_BUCKETS = KVM_SPI_SIZE + 2 };
typedef struct { uint32_t tick, low_ticks, dma; } edge_sample;
static volatile struct {
    uint32_t count, falls, rises, repeated_level, early, early_armed;
    uint32_t armed_at_rise[EDGE_RX_BUCKETS];
    uint32_t unarmed_at_rise[EDGE_RX_BUCKETS];
    edge_sample early_history[EDGE_HISTORY];
} spi_trace;
static volatile uint32_t nss_epoch;
static volatile bool trace_armed;
static uint32_t arm_epoch, last_fall;
static bool last_level, trace_has_fall;

void EXTI7_0_IRQHandler(void) __attribute__((interrupt("machine")));
void EXTI7_0_IRQHandler(void)
{
    const uint32_t stamp=ticks();
    if (!(EXTI->INTFR & BIT_AT(NSS))) return;
    EXTI->INTFR=BIT_AT(NSS);
    const bool high=pa_read(NSS);
    const unsigned rx_left=DMA1_Channel2->CNTR;
    const unsigned tx_left=DMA1_Channel3->CNTR;
    ++spi_trace.count;
    if (high==last_level) ++spi_trace.repeated_level;
    last_level=high;
    if (!high) {
        ++spi_trace.falls;
        last_fall=stamp;
        trace_has_fall=true;
        return;
    }
    ++spi_trace.rises;
    ++nss_epoch;
    const unsigned bin=rx_left < EDGE_RX_BUCKETS ? rx_left : EDGE_RX_BUCKETS-1;
    if (trace_armed) ++spi_trace.armed_at_rise[bin];
    else ++spi_trace.unarmed_at_rise[bin];
    if (trace_has_fall && rx_left>1) {
        const unsigned i=spi_trace.early++ % EDGE_HISTORY;
        if (trace_armed) ++spi_trace.early_armed;
        spi_trace.early_history[i]=(edge_sample){
            stamp, stamp-last_fall, (rx_left & 255u) | ((tx_left & 255u)<<8) |
                                   (trace_armed ? (1u<<16) : 0),
        };
    }
    trace_has_fall=false;
}

static inline bool nss_rise_pending(void) { return arm_epoch!=nss_epoch; }
#else
static inline bool nss_rise_pending(void) { return (EXTI->INTFR & BIT_AT(NSS))!=0; }
#endif

static void stop_dma(void)
{
#ifdef KVM_SPI_EDGE_TRACE
    trace_armed=false;
#endif
    SPI1->CTLR2 = 0;
    DMA1_Channel2->CFGR = 0;
    DMA1_Channel3->CFGR = 0;
    dma_barrier();
    spi_reset(); /* clear stale preloaded bytes even after a partial frame */
    armed = seen_low = false;
#ifdef KVM_MSC
    disk_block_reply=false;
#endif
}

static void arm(void)
{
    if (!pa_read(NSS)) return;
    unsigned len=KVM_SPI_SIZE;
#ifdef KVM_MSC
    if (disk_block_reply) len=KVM_DISK_FRAME;
    else
#endif
#ifdef KVM_SINGLE_UPDATE
    if (upgrade_reply) memcpy(tx,upgrade_ack,KVM_SPI_SIZE);
    else
#endif
    kvm_hid_spi_preload(&target, tx);
#ifdef KVM_SPI_EDGE_TRACE
    arm_epoch=nss_epoch;
#else
    EXTI->INTFR = BIT_AT(NSS);
#endif
    DMA1->INTFCR = DMA_CGIF2 | DMA_CGIF3;
    DMA1_Channel2->PADDR = (uint32_t)(uintptr_t)&SPI1->DATAR;
    DMA1_Channel3->PADDR = (uint32_t)(uintptr_t)&SPI1->DATAR;
    DMA1_Channel2->MADDR = (uint32_t)(uintptr_t)rx;
    DMA1_Channel3->MADDR = (uint32_t)(uintptr_t)
#ifdef KVM_MSC
        (disk_block_reply?disk_reply:tx);
#else
        tx;
#endif
    DMA1_Channel2->CNTR = len+1; /* extra byte catches an overlong transaction */
    DMA1_Channel3->CNTR = len;
    dma_barrier();
    DMA1_Channel2->CFGR = DMA_CFGR2_PL | DMA_CFGR2_MINC | DMA_CFGR2_EN;
    DMA1_Channel3->CFGR = DMA_CFGR3_PL_1 | DMA_CFGR3_DIR | DMA_CFGR3_MINC | DMA_CFGR3_EN;
    SPI1->CTLR2 = SPI_CTLR2_RXDMAEN | SPI_CTLR2_TXDMAEN;
    SPI1->CTLR1 = SPI_CTLR1_SPE; /* hardware NSS, CPOL=CPHA=0, MSB first, 8-bit */
    armed = true;
#ifdef KVM_SPI_EDGE_TRACE
    trace_armed=true;
#endif
}

void board_start(void)
{
    pa_pull(NSS, true);
    pa_mode(SCK, IN_FLOAT);
    pa_mode(MOSI, IN_FLOAT);
    pa_mode(MISO, AF_PP);
    AFIO->EXTICR[0] &= ~AFIO_EXTICR1_EXTI4;
    EXTI->FTENR &= ~BIT_AT(NSS);
    EXTI->RTENR |= BIT_AT(NSS);
    EXTI->INTENR |= BIT_AT(NSS); /* production latches the edge without PFIC delivery */
#ifdef KVM_SPI_EDGE_TRACE
    last_level=pa_read(NSS);
    EXTI->FTENR |= BIT_AT(NSS);
    EXTI->INTFR=BIT_AT(NSS);
    NVIC_EnableIRQ(EXTI7_0_IRQn);
#endif
    usb_init();
    stop_dma();
}

void board_run(void)
{
    usb_poll(true); /* self powered from J1; J2 VBUS is not wired */
    if (usb_take_link_change()) {
        DIAG(usb_rearm); stop_dma();
#ifdef KVM_MSC
        disk_ready=false;
#endif
    }
    uint32_t now = board_ms();
    /* Sample the sticky rise before the pin. If NSS rises between the
     * samples, a stale low must never be paired with the new pending edge.
     * A rise that arrives after both reads is handled on the next loop. */
    const bool rise = nss_rise_pending();
    const bool high = pa_read(NSS);
#ifdef KVM_TEST_NSS_AFTER_SAMPLE
    KVM_TEST_NSS_AFTER_SAMPLE();
#endif
    if (!armed) arm();
    else if (!high) {
        if (!seen_low) { seen_low = true; low_since = now; }
        /* A new frame arrived before we serviced the previous edge, or
         * the master died halfway through. Never join their byte streams. */
        if (rise) {
            DIAG(nss_overlap);
            stop_dma();
        } else if (now - low_since >=
#ifdef KVM_MSC
                   (disk_block_reply?8u:3u)
#else
                   3u
#endif
        ) {
            DIAG(nss_timeout);
            stop_dma();
        }
    } else if (seen_low || rise) {
        const unsigned rx_left=DMA1_Channel2->CNTR, tx_left=DMA1_Channel3->CNTR;
        const unsigned bus=SPI1->STATR, dma_status=DMA1->INTFR;
        const bool bad_count=rx_left!=1 || tx_left!=0;
        const bool bad_dma=(dma_status & (DMA_TEIF2 | DMA_TEIF3))!=0;
        const bool bad_spi=(bus & (SPI_STATR_RXNE | SPI_STATR_OVR | SPI_STATR_UDR |
                                   SPI_STATR_MODF | SPI_STATR_BSY))!=0;
        const bool valid=!(bad_count || bad_dma || bad_spi);
        DIAG(frame_edges);
#if defined(KVM_SPI_DIAGNOSTICS) || defined(KVM_TEST_MMIO)
        if (!valid) {
            spi_diag.last_spi_status=bus;
            spi_diag.last_rx_count=rx_left;
            spi_diag.last_tx_count=tx_left;
        }
#endif
        if (bad_count) DIAG(dma_count);
        if (bad_dma) DIAG(dma_error);
        if (bad_spi) DIAG(spi_error);
#ifdef KVM_MSC
        const bool was_disk_block=disk_block_reply;
#endif
        stop_dma();
        /* USB bus reset/suspend still clears or blocks HID reports; no VBUS sense. */
#ifdef KVM_SINGLE_UPDATE
        if (valid
#ifdef KVM_MSC
            && !was_disk_block
#endif
        ) handle_frame(rx,now);
#else
        if (valid) {
            if (!kvm_spi_valid(rx,KVM_SPI_SIZE,KVM_SPI_REQ)) DIAG(invalid_packet);
            else kvm_hid_spi_receive(&target, rx, KVM_SPI_SIZE, now);
        }
#endif
        arm();
    }
    kvm_hid_service(&target, now);
#ifdef KVM_SINGLE_UPDATE
    if (updater.committed && (uint32_t)(now-commit_ms)>=250) NVIC_SystemReset();
#endif
}
