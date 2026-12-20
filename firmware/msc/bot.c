#include "bot.h"
#include <string.h>
static uint32_t le(const uint8_t *p) {
    return (uint32_t)p[0]|(uint32_t)p[1]<<8|(uint32_t)p[2]<<16|(uint32_t)p[3]<<24;
}
static uint32_t be(const uint8_t *p) {
    return (uint32_t)p[3]|(uint32_t)p[2]<<8|(uint32_t)p[1]<<16|(uint32_t)p[0]<<24;
}
static void put(uint8_t *p,uint32_t v) {
    for (unsigned i=0;i<4;++i) p[i]=(uint8_t)(v>>(8*i));
}
static void putbe(uint8_t *p,uint32_t v) {
    for (unsigned i=0;i<4;++i) p[3-i]=(uint8_t)(v>>(8*i));
}
void bot_reset(bot *m) { memset(m,0,sizeof *m); }
static void finish(bot *m) { m->state=m->zlp?BOT_ZLP:BOT_CSW; }
static void result(bot *m,bool in,uint32_t size,bool media) {
    if (!size) {
        m->zlp=in && m->residue;
        if (!in && m->residue) m->state=BOT_DISCARD, m->remaining=m->residue;
        else finish(m);
        return;
    }
    if (!in || m->residue<size) {
        m->status=2; m->phase_error=true;
        m->zlp=in && m->residue;
        if (!in && m->residue) {m->state=BOT_DISCARD;m->remaining=m->residue;}
        else finish(m);
        return;
    }
    m->remaining=size; m->used=0;
    m->zlp=m->residue>size && size%64==0;
    m->state=media?BOT_READ:BOT_STATIC;
}
static void reject(bot *m,uint8_t key,uint8_t asc) {
    m->status=1; m->key=key; m->asc=asc;
}
void bot_out(bot *m,const uint8_t *p,unsigned n,unsigned sectors) {
    if (m->state==BOT_DISCARD) {
        if (!n || n>m->remaining) {m->state=BOT_DEAD;return;}
        m->remaining-=n;
        if (!m->remaining) m->state=BOT_CSW;
        return;
    }
    if (m->state!=BOT_CBW) return;
    if (n!=31 || le(p)!=0x43425355 || (p[12]&0x7f) || p[13] || !p[14] || p[14]>16) {m->state=BOT_DEAD;return;}
    const bool in=!!(p[12]&0x80);
    const uint8_t *c=p+15;
    const unsigned len=p[14];
    uint32_t size=0;
    bool media=false;
    m->tag=le(p+4);m->residue=le(p+8);m->status=0;m->phase_error=false;m->zlp=false;
    memset(m->data,0,sizeof m->data);
    /* Bound any discarded OUT transfer; malformed transports require reset. */
    if (!in && m->residue>(1u<<20)) {m->state=BOT_DEAD;return;}
    switch(c[0]) {
    case 0x00: case 0x1b: case 0x1e: /* TUR, START STOP, PREVENT/ALLOW */
        if (len<6) reject(m,5,0x24);
        break;
    case 0x03: /* REQUEST SENSE, fixed format */
        if (len<6 || (c[1]&1)) {reject(m,5,0x24);break;}
        m->data[0]=0x70;m->data[2]=m->key;m->data[7]=10;m->data[12]=m->asc;
        m->key=m->asc=0;size=c[4]<18?c[4]:18;break;
    case 0x12: /* INQUIRY */
        if (len<6 || c[1]>1) {reject(m,5,0x24);break;}
        if (c[1]) {
            if (c[2]) {reject(m,5,0x24);break;}
            m->data[3]=1;size=5;
        } else {
            m->data[1]=0x80;m->data[2]=4;m->data[3]=2;m->data[4]=31;
            memcpy(m->data+8,"SimpleKVCTRL Client     0002",28);
            size=36;
        }
        if (size>c[4]) size=c[4];
        break;
    case 0x1a: /* MODE SENSE 6, no block descriptor */
        if (len<6) {reject(m,5,0x24);break;}
        m->data[0]=3;m->data[2]=0x80;size=c[4]<4?c[4]:4;break;
    case 0x5a: /* MODE SENSE 10 */
        if (len<10) {reject(m,5,0x24);break;}
        m->data[1]=6;m->data[3]=0x80;size=c[7]||c[8]>8?8:c[8];break;
    case 0x23: /* READ FORMAT CAPACITIES */
        if (len<10) {reject(m,5,0x24);break;}
        m->data[3]=8;putbe(m->data+4,sectors);m->data[8]=2;m->data[10]=2;
        size=c[7]||c[8]>12?12:c[8];break;
    case 0x25:
        if (len<10) {reject(m,5,0x24);break;}
        putbe(m->data,sectors-1);putbe(m->data+4,512);size=8;break;
    case 0x28: case 0xa8: { /* READ 10 or 12 */
        const bool ten=c[0]==0x28;
        if (len<(ten?10:12)) {reject(m,5,0x24);break;}
        const uint32_t sector=be(c+2), count=ten?((uint32_t)c[7]<<8|c[8]):be(c+6);
        if (!count) break;
        if (sector>=sectors || count>sectors-sector) {reject(m,5,0x21);break;}
        m->offset=sector*512u;size=count*512u;media=true;break;
    }
    case 0x2f: case 0x35: /* VERIFY without data; SYNCHRONIZE CACHE */
        if (len<10 || (c[0]==0x2f && (c[1]&6))) reject(m,5,0x24);
        break;
    case 0x0a: case 0x2a: case 0xaa: case 0x04: case 0x15: case 0x55:
        reject(m,7,0x27);break; /* DATA PROTECT: no Flash write routine exists here */
    default:
        reject(m,5,0x20);break;
    }
    result(m,in,size,media);
}
bool bot_need(const bot *m,uint32_t *offset) {
    if (m->state!=BOT_READ || m->used==64) return false;
    *offset=m->offset+m->used;return true;
}
void bot_supply(bot *m,const uint8_t *p) {
    if (m->state!=BOT_READ || m->used==64) return;
    if (p) {memcpy(m->data+m->used,p,8);m->used+=8;return;}
    reject(m,3,0x11);m->zlp=true;finish(m);
}
bool bot_in(bot *m,uint8_t p[64],uint16_t *n) {
    switch (m->state) {
    case BOT_STATIC: case BOT_READ:
        if (m->state==BOT_READ && m->used!=64) return false;
        *n=m->remaining>64?64:(uint16_t)m->remaining;
        memcpy(p,m->data,*n);m->remaining-=*n;m->residue-=*n;m->offset+=*n;m->used=0;
        if (!m->remaining) finish(m);
        return true;
    case BOT_ZLP:
        *n=0;m->state=BOT_CSW;return true;
    case BOT_CSW:
        put(p,0x53425355);put(p+4,m->tag);put(p+8,m->residue);p[12]=m->status;*n=13;
        m->state=m->phase_error?BOT_DEAD:BOT_CBW;
        return true;
    default:return false;
    }
}
