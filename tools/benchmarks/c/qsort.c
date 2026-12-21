/* qsort.c - recursive quicksort (Lomuto partition) of 200 words.
 *
 * Why this one: real recursion, so lots of call/return pairs whose
 * return addresses change with the call site. That is the JALR pattern
 * the plan called out as a predictor weakness, and the one a return
 * address stack would fix. The partition loop also has a data-dependent
 * branch that is close to a coin flip on random input.
 *
 * The result is a checksum of the sorted array, and it returns a marker
 * value if the array is not actually sorted, so a wrong sort cannot
 * produce a plausible-looking checksum.
 */
#include <stdint.h>

#define N 200

static uint32_t a[N];

static void swap(uint32_t *p, uint32_t *q)
{
    uint32_t t = *p;
    *p = *q;
    *q = t;
}

/* noinline so the recursion really is a call, not something the
 * compiler folds away */
__attribute__((noinline)) static void quicksort(int lo, int hi)
{
    while (lo < hi) {
        uint32_t pivot = a[hi];
        int i = lo;
        for (int j = lo; j < hi; j++) {
            if (a[j] < pivot) {
                swap(&a[i], &a[j]);
                i++;
            }
        }
        swap(&a[i], &a[hi]);
        quicksort(lo, i - 1);   /* recurse on the left part */
        lo = i + 1;             /* loop on the right part */
    }
}

uint32_t bench(void)
{
    uint32_t x = 2024u;
    for (int i = 0; i < N; i++) {
        x = x * 1664525u + 1013904223u;
        a[i] = x >> 8;
    }

    quicksort(0, N - 1);

    uint32_t sum = 0;
    for (int i = 0; i < N; i++) {
        if (i > 0 && a[i - 1] > a[i])
            return 0xBAD5u;     /* not sorted */
        sum = (sum << 5) - sum + a[i];   /* sum * 31 + a[i] */
    }
    return sum;
}
