#ifndef KVM_DISK_H
#define KVM_DISK_H
#include "read_exchange.h"
#include "disk_layout.h"  /* generated for both chips from the same FAT image */
enum { DISK_FLASH_BASE = 0x08000000 };
_Static_assert(DISK_REMOTE_BYTES % KVM_DISK_CHUNK == 0, "unaligned disk blocks");
#endif
