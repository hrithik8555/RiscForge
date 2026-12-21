/* matmul.c - 8x8 integer matrix multiply.
 *
 * Why this one: nested loops around a multiply, and on RV32I every
 * multiply is a call into libgcc's __mulsi3, which is itself a small
 * shift-and-add loop. So this is call-heavy and loop-heavy at the same
 * time, which is a fair picture of what integer math costs on a core
 * without the M extension. The result mixes the trace and the total so
 * a transposed or partial result does not match by accident.
 */
#include <stdint.h>

#define N 8

static uint32_t A[N][N], B[N][N], C[N][N];

uint32_t bench(void)
{
    uint32_t x = 7u;
    for (int i = 0; i < N; i++) {
        for (int j = 0; j < N; j++) {
            x = x * 1103515245u + 12345u;
            A[i][j] = (x >> 16) & 0xFFu;
            x = x * 1103515245u + 12345u;
            B[i][j] = (x >> 16) & 0xFFu;
        }
    }

    for (int i = 0; i < N; i++) {
        for (int j = 0; j < N; j++) {
            uint32_t acc = 0;
            for (int k = 0; k < N; k++)
                acc += A[i][k] * B[k][j];
            C[i][j] = acc;
        }
    }

    uint32_t trace = 0, total = 0;
    for (int i = 0; i < N; i++) {
        trace += C[i][i];
        for (int j = 0; j < N; j++)
            total += C[i][j];
    }
    return (trace << 16) ^ total;
}
