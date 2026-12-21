/* link.ld - layout for the C benchmarks.
 *
 * Everything starts at 0 because that is the reset PC. Code, then
 * read-only data, then data and bss, all packed low. The whole loaded
 * image (code + rodata + data) has to fit in the 4 KiB instruction
 * memory, since the testbench writes the same image into both
 * memories; the build script checks that. bss and the stack only live
 * in the 16 KiB data memory.
 */
OUTPUT_ARCH("riscv")
ENTRY(_start)

SECTIONS
{
  . = 0x00000000;
  .text.init : { *(.text.init) }
  . = ALIGN(4);
  .text : { *(.text) *(.text.*) }
  . = ALIGN(4);
  .rodata : { *(.rodata) *(.rodata.*) *(.srodata) *(.srodata.*) }
  . = ALIGN(4);
  .data : { *(.data) *(.data.*) *(.sdata) *(.sdata.*) }
  . = ALIGN(4);
  .bss : { *(.bss) *(.bss.*) *(.sbss) *(.sbss.*) *(COMMON) }
  . = ALIGN(4);
  _end = .;
}
