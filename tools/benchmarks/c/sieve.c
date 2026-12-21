/* sieve.c - sieve of Eratosthenes for primes below 4000.
 *
 * Why this one: long, very predictable loops (the marking loop almost
 * always continues) plus byte loads and stores into a 4 KB array. It is
 * the "easy for a predictor" end of the suite, which is useful as a
 * contrast to qsort. The result is the sum of the primes found.
 */
#include <stdint.h>

#define LIMIT 4000

static uint8_t composite[LIMIT];

uint32_t bench(void)
{
    for (int i = 2; i < 64; i++) {          /* 63 * 63 > 4000 */
        if (composite[i])
            continue;
        for (int j = i + i; j < LIMIT; j += i)
            composite[j] = 1;
    }

    uint32_t sum = 0;
    for (int i = 2; i < LIMIT; i++)
        if (!composite[i])
            sum += (uint32_t)i;
    return sum;
}
