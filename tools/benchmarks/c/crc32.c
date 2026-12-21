/* crc32.c - bitwise CRC-32 over 512 pseudo-random bytes.
 *
 * Why this one: a tight inner loop over 8 bits per byte with a
 * data-dependent decision each time, which is the kind of loop a branch
 * predictor lives or dies on. The input comes from a linear congruential
 * generator (Numerical Recipes constants) so there is no .data to load.
 * RV32I has no multiply, so the LCG step calls libgcc's __mulsi3; that is
 * realistic for this ISA, and it is a real call/return in the profile.
 */
#include <stdint.h>

static uint8_t buf[512];

uint32_t bench(void)
{
    uint32_t x = 12345u;
    for (int i = 0; i < 512; i++) {
        x = x * 1103515245u + 12345u;
        buf[i] = (uint8_t)(x >> 16);
    }

    uint32_t crc = 0xFFFFFFFFu;
    for (int i = 0; i < 512; i++) {
        crc ^= buf[i];
        for (int b = 0; b < 8; b++) {
            if (crc & 1u)
                crc = (crc >> 1) ^ 0xEDB88320u;
            else
                crc = crc >> 1;
        }
    }
    return ~crc;
}
