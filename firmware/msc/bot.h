#ifndef KVM_MSC_BOT_H
#define KVM_MSC_BOT_H
#include <stdbool.h>
#include <stdint.h>
enum { BOT_CBW, BOT_STATIC, BOT_READ, BOT_DISCARD, BOT_ZLP, BOT_CSW, BOT_DEAD };
typedef struct {
    uint32_t residue, tag, remaining, offset;
    uint8_t state, status, key, asc, used;
    bool zlp, phase_error;
    uint8_t data[64];
} bot;
void bot_reset(bot *m);
void bot_out(bot *m, const uint8_t *p, unsigned n, unsigned sectors);
bool bot_in(bot *m, uint8_t p[64], uint16_t *n);
bool bot_need(const bot *m, uint32_t *offset);
void bot_supply(bot *m, const uint8_t *p);
#endif
