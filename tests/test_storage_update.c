#include "../firmware/update/update.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
static uint8_t memory[U1_FLASH_SIZE], before[U1_FLASH_SIZE], shard[UP_DISK_LIMIT];
static unsigned writes,cut;
static int restrict_disk;
static const uint8_t *read_page(uint32_t at) {assert(at<U1_FLASH_SIZE);return memory+at;}
static bool change(uint32_t at,const uint8_t *page)
{
    assert(!(at%UP_PAGE) && at+UP_PAGE<=U1_FLASH_SIZE);
    if (restrict_disk) assert(at>=UP_FREE && at<=UP_DISK_RECORD);
    if (++writes==cut) {
        /* Torn erase or program leaves an invalid publication record if touched. */
        if (page) memcpy(memory+at,page,5);
        else memset(memory+at,0xff,5);
        return false;
    }
    if (page) memcpy(memory+at,page,UP_PAGE); else memset(memory+at,0xff,UP_PAGE);
    return true;
}
static bool write_page(uint32_t at,const uint8_t *page){return change(at,page);}
static bool erase(uint32_t at){return change(at,NULL);}
static const up_flash flash={read_page,write_page,erase};
static bool update(up_receive *r,uint16_t n,uint32_t crc)
{
    if (!up_disk_begin(r,&flash,n,crc)) return false;
    for (unsigned i=0;i<n;i+=4)
        if (!up_data(r,&flash,(uint16_t)i,shard+i)) return false;
    return up_commit(r,&flash);
}
int main(void)
{
    assert(UP_FREE==0x5a00 && UP_DISK_RECORD==0xf700 && UP_DISK_LIMIT==40192);
    memset(memory,0xff,sizeof memory);
    memset(memory,0xcc,UP_FREE);
    for (unsigned i=0;i<sizeof shard;++i) shard[i]=(uint8_t)(i+(i>>8));
    restrict_disk=1;
    up_receive r={0};
    const uint32_t old_crc=up_crc32(shard,UP_PAGE);
    assert(update(&r,UP_PAGE,old_crc) && up_disk_verify(&flash,UP_PAGE,old_crc));
    memcpy(before,memory,sizeof memory);
    shard[0]^=0xb1;
    const uint32_t crc=up_crc32(shard,sizeof shard);
    writes=0;
    assert(!up_disk_begin(&r,&flash,UP_DISK_LIMIT+UP_PAGE,crc)&&!writes);
    assert(up_disk_begin(&r,&flash,UP_DISK_LIMIT,crc));
    assert(!up_disk_valid(&flash,UP_PAGE,old_crc) && !up_disk_valid(&flash,UP_DISK_LIMIT,crc));
    assert(!up_begin(&r,&flash,UP_PAGE,crc));
    assert(up_data(&r,&flash,0,shard)&&up_data(&r,&flash,0,shard));
    assert(!up_data(&r,&flash,0,shard+1)&&r.used==4);
    assert(!up_commit(&r,&flash));
    for (unsigned fail=1;fail<=UP_DISK_LIMIT/UP_PAGE+2;++fail) {
        memcpy(memory,before,sizeof memory);
        r=(up_receive){0};writes=0;cut=fail;
        assert(!update(&r,UP_DISK_LIMIT,crc));
        assert(!up_disk_valid(&flash,UP_DISK_LIMIT,crc));
        if (up_disk_valid(&flash,UP_PAGE,old_crc))
            assert(up_disk_verify(&flash,UP_PAGE,old_crc));
        assert(!memcmp(memory,before,UP_FREE));
        r=(up_receive){0};writes=0;cut=0;
        assert(update(&r,UP_DISK_LIMIT,crc)&&up_disk_verify(&flash,UP_DISK_LIMIT,crc));
        assert(!memcmp(memory,before,UP_FREE));
    }
    r=(up_receive){0};
    assert(!update(&r,UP_DISK_LIMIT,crc^1u) && !up_disk_valid(&flash,UP_DISK_LIMIT,crc));
    assert(!memcmp(memory,before,UP_FREE));
    /* Normal U1 application staging cannot modify the storage or its marker. */
    r=(up_receive){0};restrict_disk=0;
    assert(up_begin(&r,&flash,UP_PAGE,up_crc32(shard,UP_PAGE)));
    assert(!up_disk_begin(&r,&flash,UP_PAGE,old_crc));
    for (unsigned i=0;i<UP_PAGE;i+=4) assert(up_data(&r,&flash,(uint16_t)i,shard+i));
    assert(up_commit(&r,&flash) && up_install(&flash));
    assert(up_verify(&flash,UP_PAGE,up_crc32(shard,UP_PAGE)));
    assert(!up_disk_valid(&flash,UP_DISK_LIMIT,crc));
    puts("Storage: 159 torn-write points, exact bounds, CRC, retry, and boot/app isolation passed");
}
