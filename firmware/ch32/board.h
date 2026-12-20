#ifndef KVM_CH32_BOARD_H
#define KVM_CH32_BOARD_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <ch32x035.h>
#include <ch32x035_usb.h>

#if !defined(KVM_U1) || (KVM_U1 != 0 && KVM_U1 != 1)
#error "Specify KVM_U1=1 (HID) or KVM_U1=0 (controller)"
#endif

/* Configure PA0..15 without touching other pins. WCH CH32X03x has only
 * push-pull GPIO; the OLED bus switches between floating input and low. */
enum { OUT_PP = 1, IN_FLOAT = 4, IN_PULL = 8, AF_PP = 9 };
enum { SELECT = 0, OE_N = 1, NSS = 4, SCK = 5,
       MISO = 6, MOSI = 7, SCL = 10, SDA = 11 };
#define BIT_AT(n) (UINT32_C(1) << (n))
static inline void pa_mode(unsigned n, unsigned mode)
{
    volatile uint32_t *reg = n < 8 ? &GPIOA->CFGLR : &GPIOA->CFGHR;
    unsigned shift = (n & 7) * 4;
    *reg = (*reg & ~(15u << shift)) | (mode << shift);
}
static inline void pa_write(unsigned n, bool high)
{
    GPIOA->BSHR = BIT_AT(n + (high ? 0 : 16));
}
static inline bool pa_read(unsigned n) { return (GPIOA->INDR & BIT_AT(n)) != 0; }
static inline void pa_pull(unsigned n, bool up)
{
    pa_write(n, up);
    pa_mode(n, IN_PULL);
}
static inline void spi_reset(void)
{
    RCC->APB2PRSTR |= RCC_SPI1RST;
    RCC->APB2PRSTR &= ~RCC_SPI1RST;
}
static inline void dma_barrier(void) { __asm__ volatile ("" ::: "memory"); }

/* Free-running HCLK SysTick. Sample the low word often enough to extend it
 * (one rollover every ~89 s). Unsigned elapsed arithmetic tolerates wrap. */
static inline uint32_t ticks(void) { return (uint32_t)SysTick->CNT; }
static inline uint32_t elapsed(uint32_t start) { return ticks() - start; }
enum { TICKS_US = 48, TICKS_MS = 48000 };
uint32_t board_ms(void);
void board_start(void);
void board_run(void);
#endif
