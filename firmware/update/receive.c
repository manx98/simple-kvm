#include "update.h"
#include <string.h>
enum { META_MAGIC = 0x324d564b }; /* KVM2: incompatible with the old layout */
uint32_t up_crc32(const void *ptr, size_t n)
{
    const uint8_t *p = ptr;
    uint32_t c = UINT32_MAX;
    while (n--) {
        c ^= *p++;
        for (unsigned i = 0; i < 8; ++i)
            c = (c >> 1) ^ ((0u - (c & 1u)) & UINT32_C(0xedb88320));
    }
    return ~c;
}
uint16_t up_u16(const uint8_t *p) { return (uint16_t)(p[0] | (uint16_t)p[1] << 8); }
uint32_t up_u32(const uint8_t *p) { return up_u16(p) | ((uint32_t)up_u16(p+2) << 16); }
static void put32(uint8_t *p, uint32_t v)
{
    for (unsigned i = 0; i < 4; ++i) p[i] = (uint8_t)(v >> (i*8));
}
static bool good_size(uint32_t n,uint32_t limit) { return n && n <= limit && !(n % UP_PAGE); }

static bool record(const uint8_t *p, uint32_t *n, uint32_t *crc,uint32_t limit)
{
    *n=up_u32(p+4); *crc=up_u32(p+8);
    return up_u32(p)==META_MAGIC && good_size(*n,limit) && up_u32(p+12)==up_crc32(p,12);
}
static bool record_write(const up_flash *f, uint32_t where, uint16_t len, uint32_t crc)
{
    uint8_t b[UP_PAGE];
    memset(b,255,sizeof b);
    put32(b,META_MAGIC); put32(b+4,len); put32(b+8,crc); put32(b+12,up_crc32(b,12));
    return f->write_page(where,b);
}
static bool begin(up_receive *u,const up_flash *f,uint16_t n,uint32_t crc,
                  uint32_t limit,uint32_t meta)
{
    if (!good_size(n,limit) || u->committed) return false;
    u->active=false;
    if (!f->erase_page(meta)) return false;
    u->active=true;u->used=0;u->total=n;u->crc=crc;
    return true;
}

bool up_begin(up_receive *u,const up_flash *f,uint16_t n,uint32_t crc)
{
#ifdef KVM_MSC
    if (u->active && u->disk) return false;
    u->disk=false;
#endif
    return begin(u,f,n,crc,UP_LIMIT,UP_META);
}

#ifdef KVM_MSC
bool up_disk_begin(up_receive *u,const up_flash *f,uint16_t n,uint32_t crc)
{
    if (u->active && !u->disk) return false;
    u->disk=true;
    return begin(u,f,n,crc,UP_DISK_LIMIT,UP_DISK_RECORD);
}

bool up_disk_valid(const up_flash *f,uint16_t size,uint32_t expected)
{
    uint32_t n,crc;
    return record(f->read(UP_DISK_RECORD),&n,&crc,UP_DISK_LIMIT) && n==size && crc==expected;
}

bool up_disk_verify(const up_flash *f,uint16_t size,uint32_t crc)
{
    return up_disk_valid(f,size,crc) && up_crc32(f->read(UP_FREE),size)==crc;
}
#endif

static uint32_t target(const up_receive *u)
{
#ifdef KVM_MSC
    if (u->disk) return UP_FREE;
#else
    (void)u;
#endif
    return UP_STAGE;
}

bool up_data(up_receive *u, const up_flash *f, uint16_t offset, const uint8_t *bytes)
{
    if (!u->active || u->committed || offset % 4 || offset > u->used) return false;
    /* CTRL can lose an ACK anywhere in a HID chunk. Replayed words must
     * match bytes already accepted, without advancing or rewriting Flash. */
    if (offset < u->used) {
        const uint32_t complete = u->used - u->used % UP_PAGE;
        const uint8_t *prev = offset < complete ? f->read(target(u) + offset)
                                                : u->page + offset % UP_PAGE;
        return memcmp(prev,bytes,4)==0;
    }
    if (u->total-u->used < 4) return false;
    memcpy(u->page+(offset%UP_PAGE),bytes,4);
    u->used += 4;
    if (!(u->used % UP_PAGE) && !f->write_page(target(u)+u->used-UP_PAGE, u->page)) {
        u->active=false; return false;
    }
    return true;
}
bool up_commit(up_receive *u, const up_flash *f)
{
    if (!u->active || u->used != u->total || u->committed || up_crc32(f->read(target(u)),u->total) != u->crc)
        return false;
#ifdef KVM_MSC
    if (u->disk) {
        if (!record_write(f,UP_DISK_RECORD,u->total,u->crc)) return false;
        u->active=false;return true;
    }
#endif
    if (!record_write(f,UP_META,u->total,u->crc)) return false;
    u->committed=true; u->active=false;
    return true;
}
bool up_verify(const up_flash *f, uint16_t size, uint32_t expected)
{
    uint32_t n, crc;
    return record(f->read(UP_RECEIPT), &n, &crc,UP_LIMIT) && n==size && crc==expected &&
           up_crc32(f->read(UP_APP),n)==crc;
}
bool up_install(const up_flash *f)
{
    uint32_t n,crc;
    if (!record(f->read(UP_META), &n, &crc,UP_LIMIT)) {
        /* A matching receipt protects installed updates; initial SDI image
         * deliberately has no receipt and is trusted as provisioned. */
        if (record(f->read(UP_RECEIPT), &n, &crc,UP_LIMIT)) return up_crc32(f->read(UP_APP),n)==crc;
        return up_u32(f->read(UP_APP)) != UINT32_MAX && up_u32(f->read(UP_APP)) != 0;
    }
    if (up_crc32(f->read(UP_STAGE),n) != crc) return false;
    uint8_t page[UP_PAGE];
    for (uint32_t pos=0; pos<n; pos+=UP_PAGE) {
        if (!memcmp(f->read(UP_APP+pos), f->read(UP_STAGE+pos), UP_PAGE)) continue;
        memcpy(page,f->read(UP_STAGE+pos),sizeof page);
        if (!f->write_page(UP_APP+pos,page)) return false;
    }
    if (up_crc32(f->read(UP_APP),n)!=crc || !record_write(f,UP_RECEIPT,(uint16_t)n,crc))
        return false;
    /* Only erase the validated stage record after the complete copy and receipt. */
    (void)f->erase_page(UP_META);
    return true;
}
