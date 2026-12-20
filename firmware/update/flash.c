#include "update.h"
#include "../ch32/board.h"
#include <string.h>
#define PHYS UINT32_C(0x08000000)
#define KEY1 UINT32_C(0x45670123)
#define KEY2 UINT32_C(0xcdef89ab)
#define FLAGS (FLASH_STATR_WRPRTERR | FLASH_STATR_EOP)
static const uint8_t *rd(uint32_t a) { return (const uint8_t *)(uintptr_t)(PHYS+a); }
static bool ready(void)
{
    for (uint32_t i=0;i<UINT32_C(5000000);++i)
        if (!(FLASH->STATR&FLASH_STATR_BSY)) return !(FLASH->STATR&FLASH_STATR_WRPRTERR);
    return false;
}
static bool allowed(uint32_t a)
{
    return !(a%UP_PAGE) && ((a>=UP_APP && a<UP_APP+UP_LIMIT) || a==UP_RECEIPT ||
           (a>=UP_STAGE && a<UP_STAGE+UP_LIMIT) || a==UP_META
#if defined(KVM_MSC) && KVM_U1
           || (a>=UP_FREE && a<=UP_DISK_RECORD)
#endif
    );
}
static bool unlock(void)
{
    FLASH->STATR = FLAGS;
    if (!ready()) return false;
    if (FLASH->CTLR & FLASH_CTLR_LOCK) { FLASH->KEYR=KEY1; FLASH->KEYR=KEY2; }
    if (FLASH->CTLR & FLASH_CTLR_FLOCK) { FLASH->MODEKEYR=KEY1; FLASH->MODEKEYR=KEY2; }
    return !(FLASH->CTLR & (FLASH_CTLR_LOCK|FLASH_CTLR_FLOCK));
}
static void locked(void)
{
    FLASH->CTLR &= ~(FLASH_CTLR_FTER|FLASH_CTLR_FTPG);
    FLASH->CTLR |= FLASH_CTLR_FLOCK|FLASH_CTLR_LOCK;
}
static bool erase_unlocked(uint32_t a)
{
    FLASH->CTLR = (FLASH->CTLR & ~FLASH_CTLR_FTPG)|FLASH_CTLR_FTER;
    FLASH->ADDR=PHYS+a;
    FLASH->CTLR|=FLASH_CTLR_STRT;
    const bool ok=ready();
    FLASH->CTLR &= ~FLASH_CTLR_FTER;
    for (unsigned i=0; ok && i<UP_PAGE; ++i)
        if (((volatile const uint8_t *)rd(a))[i]!=255) return false;
    return ok;
}
static bool erase(uint32_t a)
{
    if (!allowed(a) || !unlock()) return false;
    const bool ok=erase_unlocked(a);
    locked();
    return ok;
}
static bool write_page(uint32_t a,const uint8_t *data)
{
    if (!allowed(a) || !unlock()) return false;
    bool ok=erase_unlocked(a);
    if (ok) {
        FLASH->CTLR|=FLASH_CTLR_FTPG;
        FLASH->CTLR|=FLASH_CTLR_BUFRST;
        ok=ready();
    }
    for(unsigned i=0; ok && i<UP_PAGE; i+=4) {
        *(volatile uint32_t *)(uintptr_t)(PHYS+a+i)=up_u32(data+i);
        FLASH->CTLR|=FLASH_CTLR_BUFLOAD;
        ok=ready();
    }
    if (ok) {
        FLASH->ADDR=PHYS+a;
        FLASH->CTLR|=FLASH_CTLR_STRT;
        ok=ready();
    }
    locked();
    return ok && !memcmp(rd(a),data,UP_PAGE);
}
const up_flash up_board_flash={rd,write_page,erase};
bool up_wch_rom_select(void)
{
    if (!(FLASH->STATR&FLASH_STATR_BOOT_AVA) || (FLASH->STATR&FLASH_STATR_BSY)) return false;
    if (FLASH->STATR&FLASH_STATR_BOOT_LOCK) {
        FLASH->BOOT_MODEKEYR=KEY1; FLASH->BOOT_MODEKEYR=KEY2;
    }
    FLASH->STATR=FLASH_STATR_BOOT_MODE; /* do not write 1 to W1C status flags */
    return (FLASH->STATR&FLASH_STATR_BOOT_MODE)!=0;
}
