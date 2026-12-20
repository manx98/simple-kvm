#include "update.h"
#include "../ch32/board.h"
int main(void)
{
    /* Keep all I/O as reset configured. Vendor startup at the relocated APP
     * will establish sp/gp/mtvec and reinitialize RAM before using the board. */
    if (up_install(&up_board_flash)) {
        const uintptr_t start=UP_APP;
        __asm__ volatile ("csrci mstatus,8; fence.i; jr %0" :: "r"(start) : "memory");
    }
    /* Do not jump into a half-written app. Reset retries a validated stage;
     * hardware BOOT/SDI is the fallback on persistent flash failure. */
    for (;;) {}
}
