#include <assert.h>
#include <stdio.h>
#include "../firmware/msc/read_exchange.h"

static unsigned calls;
static unsigned failure_step, corrupt_step;
static uint8_t old_seq, reply_seq, reply_code;
static const uint8_t requested[]={0x80,0x11,0x23,0x45,0x67,0x89,0x00,0x9a};
static const uint8_t returned[]={0xdb,0xca,0x01,0x23,0x45,0x67,0x89,0xef};

static bool spi(void *ctx,const uint8_t *tx,uint8_t *rx)
{
    assert(ctx==NULL);
    assert(kvm_spi_valid(tx,KVM_SPI_SIZE,KVM_SPI_REQ));
    ++calls;
    if (calls==1) {
        assert(tx[1]==0xff && tx[2]==KVM_SPI_DISK_READ);
        assert(!memcmp(tx+3,requested,sizeof requested));
        kvm_spi_pack(rx,KVM_SPI_ACK,old_seq,KVM_SPI_OK,requested);
    } else {
        assert(calls==2 && tx[2]==KVM_SPI_POLL);
        kvm_spi_pack(rx,KVM_SPI_ACK,reply_seq,reply_code,returned);
    }
    if (calls==corrupt_step) rx[11]^=0x80;
    return calls!=failure_step;
}

static void check(uint8_t old,uint8_t seq,uint8_t reply,unsigned fail,unsigned corrupt,
                  uint8_t status,unsigned step_count)
{
    uint8_t out[8]={0};
    old_seq=old; reply_seq=seq; reply_code=reply;
    failure_step=fail; corrupt_step=corrupt; calls=0;
    assert(kvm_disk_fast_read(spi,0xff,requested,out)==status);
    assert(calls==step_count);
    if (status==KVM_SPI_OK) assert(!memcmp(out,returned,sizeof out));
    else assert(!memcmp(out,(uint8_t[8]){0},sizeof out));
}

int main(void)
{
    check(0,0xff,KVM_SPI_OK,0,0,KVM_SPI_OK,2);
    check(0xff,0xff,KVM_SPI_OK,0,0,KVM_SPI_NO_ACK,1); /* collision */
    check(0,0,KVM_SPI_OK,0,0,KVM_SPI_NO_ACK,2); /* stale reply */
    check(0,0xff,KVM_SPI_BUSY,0,0,KVM_SPI_NO_ACK,2);
    check(0,0xff,KVM_SPI_NO_ACK,0,0,KVM_SPI_NO_ACK,2);
    check(0,0xff,KVM_SPI_INVALID,0,0,KVM_SPI_INVALID,2); /* pair failure */
    for (unsigned step=1; step<=2; ++step) {
        check(0,0xff,KVM_SPI_OK,step,0,KVM_SPI_NO_ACK,step);
        check(0,0xff,KVM_SPI_OK,0,step,KVM_SPI_NO_ACK,step);
    }
    puts("MSC disk fast exchange tests passed");
    return 0;
}
