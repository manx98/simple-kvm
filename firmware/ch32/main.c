#include "board.h"

uint32_t board_ms(void)
{
    static uint32_t base, ms;
    uint32_t count = elapsed(base) / TICKS_MS;
    base += count * TICKS_MS;
    ms += count;
    return ms;
}

int main(void)
{
    /* SystemInit from the pinned EVT startup already configured 48 MHz HSI. */
    RCC->APB2PCENR |= RCC_AFIOEN | RCC_IOPAEN | RCC_IOPBEN | RCC_IOPCEN | RCC_SPI1EN;
    RCC->AHBPCENR |= RCC_DMA1EN | RCC_USBFS;
    SysTick->CTLR = 0;
    SysTick->CNT = 0;
    SysTick->CMP = UINT64_MAX;
    SysTick->SR = 0;
    SysTick->CTLR = 5; /* enable, HCLK, no reload, no interrupt */
    board_start();
    for (;;) board_run();
}
