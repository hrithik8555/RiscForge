/* host_main.c - runs one benchmark natively on the build machine.
 *
 * The expected answer for each C benchmark comes from compiling the same
 * source with the host gcc and running it, not from our emulator. That
 * makes it a fully independent check: if the RISC-V compiler, the
 * emulator, or the RTL gets something wrong, the native answer will not
 * match. All benchmark math uses uint32_t, so the result is the same on
 * a 64-bit host.
 */
#include <stdint.h>
#include <stdio.h>

uint32_t bench(void);

int main(void)
{
    printf("%u\n", (unsigned)bench());
    return 0;
}
