#include "../firmware/update/update.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
static uint8_t mockmem[U1_FLASH_SIZE], image[512], full[UP_LIMIT], saved[U1_FLASH_SIZE];
static unsigned operations, failat;
static bool destructive;
static const uint8_t *read_flash(uint32_t at) { assert(at < sizeof mockmem); return mockmem+at; }
static bool modify(uint32_t at, const uint8_t *p) {
    assert(at>=UP_APP && at+UP_PAGE<=UP_FREE && !(at%UP_PAGE));
    if (++operations == failat) {
        if (destructive) memset(mockmem+at,0xff,63); /* torn erase/program */
        return false;
    }
    if(p) memcpy(mockmem+at,p,UP_PAGE); else memset(mockmem+at,0xff,UP_PAGE);
    return true;
}
static bool write_page(uint32_t at,const uint8_t*p) { return modify(at,p); }
static bool erase(uint32_t at) { return modify(at,NULL); }
static const up_flash io={read_flash,write_page,erase};
static void reset_mock(void) {
    memset(mockmem,0xff,sizeof mockmem);
    memset(mockmem+UP_APP,0x77,UP_PAGE);
    operations=failat=0; destructive=false;
}
static void receive(up_receive *u,uint32_t crc)
{
    assert(up_begin(u,&io,sizeof image,crc));
    for (unsigned i=0;i<sizeof image;i+=4)
        assert(up_data(u,&io,(uint16_t)i,image+i));
}
static void layout_limit_and_recovery(void)
{
    assert(UP_APP==0x1000 && UP_LIMIT==9*1024 && UP_RECEIPT==0x3400);
    assert(UP_STAGE==0x3500 && UP_META==0x5900 && UP_FREE==0x5a00);
    reset_mock();
    memset(mockmem,0x33,UP_APP);
    memset(mockmem+UP_FREE,0x5a,sizeof mockmem-UP_FREE);
    for (unsigned i=0;i<sizeof full;++i) full[i]=(uint8_t)(i*17u + (i>>8));
    const uint32_t crc=up_crc32(full,sizeof full);
    up_receive u={0};
    assert(!up_begin(&u,&io,UP_LIMIT+UP_PAGE,crc) && !operations);
    assert(up_begin(&u,&io,UP_LIMIT,crc));
    for (unsigned i=0;i<UP_LIMIT;i+=4) assert(up_data(&u,&io,(uint16_t)i,full+i));
    assert(!up_data(&u,&io,UP_LIMIT,full));
    assert(up_commit(&u,&io));
    memcpy(saved,mockmem,sizeof saved);
    for (unsigned cut=1;cut<=UP_LIMIT/UP_PAGE+2;++cut) {
        memcpy(mockmem,saved,sizeof saved);
        operations=0; failat=cut; destructive=true;
        (void)up_install(&io);
        operations=failat=0; destructive=false;
        assert(up_install(&io) && up_verify(&io,UP_LIMIT,crc));
        assert(!memcmp(mockmem+UP_APP,full,sizeof full));
        assert(!memcmp(mockmem,saved,UP_APP));
        assert(!memcmp(mockmem+UP_FREE,saved+UP_FREE,sizeof mockmem-UP_FREE));
    }
}
int main(void)
{
    assert(up_crc32("123456789",9)==0xcbf43926u);
    for(unsigned i=0;i<sizeof image;++i) image[i]=(uint8_t)(i*13u);
    const uint32_t crc=up_crc32(image,sizeof image);
    up_receive u={0};
    reset_mock();
    assert(!up_begin(&u,&io,0,crc));
    assert(!up_begin(&u,&io,247,crc));
    assert(!up_begin(&u,&io,UP_LIMIT+UP_PAGE,crc));
    assert(up_begin(&u,&io,sizeof image,crc));
    assert(!up_data(&u,&io,4,image) && !up_commit(&u,&io));
    assert(up_data(&u,&io,0,image) && up_data(&u,&io,0,image));
    assert(u.used==4 && !up_data(&u,&io,0,image+4) && !up_data(&u,&io,1,image));
    for (unsigned i=4;i<UP_PAGE;i+=4) assert(up_data(&u,&io,(uint16_t)i,image+i));
    unsigned count=operations;
    assert(up_data(&u,&io,UP_PAGE-4,image+UP_PAGE-4));
    assert(!up_data(&u,&io,UP_PAGE-4,image));
    assert(u.used==UP_PAGE && operations==count);
    assert(up_install(&io) && mockmem[UP_APP]==0x77); /* partial upload */
    receive(&u,crc^1u);
    assert(!up_commit(&u,&io));
    assert(up_install(&io) && mockmem[UP_APP]==0x77); /* corrupt upload */
    memset(&u,0,sizeof u);
    receive(&u,crc); assert(up_commit(&u,&io));
    uint8_t staged[sizeof mockmem]; memcpy(staged,mockmem,sizeof staged);
    /* Fail and restart after tears during either app page, receipt, and
     * erase of the staging record. The installer must retain or recover. */
    for (unsigned cut=1;cut<=4;++cut) {
        memcpy(mockmem,staged,sizeof staged); operations=0; failat=cut; destructive=true;
        (void)up_install(&io);
        operations=failat=0; destructive=false;
        assert(up_install(&io));
        assert(up_verify(&io,sizeof image,crc));
        assert(!memcmp(mockmem+UP_APP,image,sizeof image));
    }
    mockmem[UP_APP]^=1;
    assert(!up_install(&io) && !up_verify(&io,sizeof image,crc));
    /* Interruption in first staging metadata write must not wipe old APP. */
    reset_mock(); memset(&u,0,sizeof u); receive(&u,crc);
    failat=operations+1; destructive=true;
    assert(!up_commit(&u,&io));
    assert(up_install(&io) && mockmem[UP_APP]==0x77);
    layout_limit_and_recovery();
    puts("U1 9 KiB boundary and 38 brownout cases: boot/storage untouched");
    puts("U1 stage/install: bad CRC, lost transfer, torn writes, resumed install and readback passed");
}
