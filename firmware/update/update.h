#ifndef KVM_UPDATE_H
#define KVM_UPDATE_H
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include "layout.h"
enum {
    UP_APP = U1_BOOT_SIZE, UP_LIMIT = U1_APP_SIZE, UP_PAGE = U1_PAGE_SIZE,
    UP_RECEIPT = UP_APP + UP_LIMIT, UP_STAGE = UP_RECEIPT + UP_PAGE,
    UP_META = UP_STAGE + UP_LIMIT, UP_FREE = UP_META + UP_PAGE,
    /* U2 is a layout-neutral bridge; preserve the existing wire limit. */
    UP_WIRE_LIMIT = 0x6000,
    UP_DISK_RECORD = U1_FLASH_SIZE - UP_PAGE, UP_DISK_LIMIT = UP_DISK_RECORD - UP_FREE,
    UP_BEGIN = 0x40, UP_DATA = 0x41, UP_COMMIT = 0x42, UP_VERIFY = 0x43,
    UP_ROM = 0x44, UP_VERSION = 0x45, UP_ABORT = 0x46,
    UP_DISK_VERSION = 0x48, UP_DISK_BEGIN = 0x49, UP_DISK_DATA = 0x4a,
    UP_DISK_COMMIT = 0x4b, UP_DISK_VERIFY = 0x4c, UP_DISK_ABORT = 0x4d,
    UP_DISK_EXPECT = 0x4e, /* U2 reports if its local shard matches this image */
    UP_DISK_PEER = 0x4f /* Read-only test of the U2 to U1 disk read bridge */
};
_Static_assert(UP_APP % UP_PAGE == 0 && UP_LIMIT % UP_PAGE == 0, "unaligned U1 regions");
_Static_assert(UP_FREE < U1_FLASH_SIZE, "U1 regions overlap Flash end");
typedef struct {
    const uint8_t *(*read)(uint32_t address);
    bool (*write_page)(uint32_t address, const uint8_t *data);
    bool (*erase_page)(uint32_t address);
} up_flash;
typedef struct {
    uint32_t crc;
    uint16_t total, used;
    bool active, committed;
#ifdef KVM_MSC
    bool disk;
#endif
    uint8_t page[UP_PAGE];
} up_receive;
extern const up_flash up_board_flash;
uint32_t up_crc32(const void *ptr, size_t n);
uint16_t up_u16(const uint8_t *p);
uint32_t up_u32(const uint8_t *p);
bool up_begin(up_receive *u, const up_flash *f, uint16_t total, uint32_t crc);
bool up_data(up_receive *u, const up_flash *f, uint16_t offset, const uint8_t *data);
bool up_commit(up_receive *u, const up_flash *f);
bool up_verify(const up_flash *f, uint16_t length, uint32_t crc);
#ifdef KVM_MSC
bool up_disk_begin(up_receive *u,const up_flash *f,uint16_t n,uint32_t crc);
bool up_disk_valid(const up_flash *f,uint16_t n,uint32_t crc);
bool up_disk_verify(const up_flash *f,uint16_t n,uint32_t crc);
#endif
bool up_install(const up_flash *f);
bool up_wch_rom_select(void);
#endif
