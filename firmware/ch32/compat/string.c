/* Freestanding build: no dependency on newlib, picolibc or semihosting. */
#include <stdint.h>
#include "string.h"

void *memcpy(void *dst, const void *src, size_t n)
{
    unsigned char *d = dst;
    const unsigned char *s = src;
    while (n--) *d++ = *s++;
    return dst;
}

void *memmove(void *dst, const void *src, size_t n)
{
    if ((uintptr_t)dst <= (uintptr_t)src) return memcpy(dst, src, n);
    unsigned char *d = dst;
    const unsigned char *s = src;
    while (n) { --n; d[n] = s[n]; }
    return dst;
}

void *memset(void *dst, int value, size_t n)
{
    unsigned char *d = dst;
    while (n--) *d++ = (unsigned char)value;
    return dst;
}

int memcmp(const void *a, const void *b, size_t n)
{
    const unsigned char *p = a, *q = b;
    while (n--) {
        if (*p != *q) return *p - *q;
        ++p; ++q;
    }
    return 0;
}
