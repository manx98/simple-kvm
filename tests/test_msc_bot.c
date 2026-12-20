#include "../firmware/msc/bot.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
static uint8_t cbw[31], pkt[64];
static uint16_t n;
static void cw(bot *m,uint8_t op,unsigned size,bool in,unsigned sector,unsigned count)
{
    memset(cbw,0,sizeof cbw);
    memcpy(cbw,"USBC",4);cbw[4]=42;cbw[8]=(uint8_t)size;cbw[9]=size>>8;
    cbw[12]=in?0x80:0;cbw[14]=10;cbw[15]=op;cbw[20]=sector;cbw[23]=count;
    bot_out(m,cbw,sizeof cbw,164);
}
static void csw(bot *m,int status,unsigned residue)
{
    assert(bot_in(m,pkt,&n)&&n==13&&!memcmp(pkt,"USBS",4));
    assert(pkt[4]==42&&pkt[12]==status&&(pkt[8]|(unsigned)pkt[9]<<8)==residue);
}
int main(void)
{
    bot m;bot_reset(&m);
    cw(&m,0x25,8,true,0,0);
    assert(bot_in(&m,pkt,&n)&&n==8&&pkt[3]==163&&pkt[6]==2);csw(&m,0,0);
    cw(&m,0x28,1024,true,91,2); /* cross the U2/U1 split */
    for (unsigned i=0;i<1024;i+=64) {
        assert(!bot_in(&m,pkt,&n));
        for (unsigned j=0;j<64;j+=8) {
            uint32_t at=0;
            assert(bot_need(&m,&at)&&at==91*512+i+j);
            const uint8_t data[8]={at,at>>8};
            bot_supply(&m,data);
        }
        assert(bot_in(&m,pkt,&n)&&n==64&&pkt[1]==((91*512+i)>>8));
    }
    csw(&m,0,0);
    cw(&m,0x28,512,true,164,1);
    assert(bot_in(&m,pkt,&n)&&!n);csw(&m,1,512);
    cw(&m,0x28,512,true,92,1);
    bot_supply(&m,NULL);
    assert(bot_in(&m,pkt,&n)&&!n);csw(&m,1,512);
    cw(&m,0x2a,512,false,0,1);
    assert(m.state==BOT_DISCARD);
    for(unsigned i=0;i<8;++i) bot_out(&m,pkt,64,164);
    csw(&m,1,512);
    cw(&m,0x03,18,true,0,0); /* set allocation length below */
    cbw[19]=18; /* reissue with allocation length set */
    bot_reset(&m);m.key=7;m.asc=0x27;
    bot_out(&m,cbw,31,164);
    assert(bot_in(&m,pkt,&n)&&n==18&&pkt[2]==7&&pkt[12]==0x27);
    csw(&m,0,0);
    cw(&m,0x28,256,true,1,1);
    assert(bot_in(&m,pkt,&n)&&!n);csw(&m,2,256);
    assert(m.state==BOT_DEAD);
    bot_reset(&m);
    bot_out(&m,pkt,17,164);
    assert(m.state==BOT_DEAD);
    bot_reset(&m);
    assert(m.state==BOT_CBW);
    puts("BOT: read, boundary, residue, write protection, bad CBW, reset passed");
}
