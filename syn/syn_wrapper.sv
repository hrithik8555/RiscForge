// syn_wrapper.sv - synthesis-only wrapper for the timing runs.
//
// The cores have around 110 output pins (PC, tohost, UART, halt). With
// no pin constraints, nextpnr would scatter those over the package and
// the long routes to them could end up as the reported critical path,
// which says nothing about the core. So this folds every output into
// one XOR and registers it. Yosys still has to keep all of the logic
// (every output bit affects the XOR), and every timed path is
// register-to-register inside the fabric.
//
// Memory sizes are cut down (see SYN_MEM_WORDS). The real 20 KB of asynchronous-read
// memory cannot be built on an FPGA (block RAM is synchronous), so it
// would turn into a huge pile of LUTs and swamp the comparison. Small
// LUT memories keep a one-cycle read in the path, so the cores are
// compared fairly, but the absolute Fmax is optimistic. Stage 4 changes
// the memory system and the timing gets redone then.
//
// SYN_PIPELINE picks the pipelined core; without it, the single-cycle.
// SYN_MEM_WORDS sets both memory sizes (default 64). Two sizes are worth
// running: tiny memories that become fast LUT logic, and memories big
// enough that they have to be real RAM. Block RAM reads synchronously,
// so it can only replace a memory whose address comes straight out of a
// register: the pipeline's data memory qualifies, the single-cycle
// core's does not (its address is computed in the same cycle).

`ifndef SYN_MEM_WORDS
`define SYN_MEM_WORDS 64
`endif

`default_nettype none

module syn_wrapper (
    input  logic clk,
    input  logic rst,
    output logic out
);

    logic [31:0] pc_out, tohost_data;
    logic        halted, tohost_we, uart_we;
    logic [2:0]  halt_cause;
    logic [7:0]  uart_data;
    logic        fold;

`ifdef SYN_PIPELINE
    logic [31:0] tohost_value;
    top_pipeline #(.IMEM_WORDS(`SYN_MEM_WORDS), .DMEM_WORDS(`SYN_MEM_WORDS)) u_core (
        .clk(clk), .rst(rst), .pc_out(pc_out), .halted(halted),
        .halt_cause(halt_cause), .tohost_value(tohost_value),
        .tohost_we(tohost_we), .tohost_data(tohost_data),
        .uart_we(uart_we), .uart_data(uart_data)
    );
    assign fold = ^{pc_out, halted, halt_cause, tohost_value, tohost_we,
                    tohost_data, uart_we, uart_data};
`else
    top #(.IMEM_WORDS(`SYN_MEM_WORDS), .DMEM_WORDS(`SYN_MEM_WORDS)) u_core (
        .clk(clk), .rst(rst), .pc_out(pc_out), .halted(halted),
        .halt_cause(halt_cause), .tohost_we(tohost_we),
        .tohost_data(tohost_data), .uart_we(uart_we), .uart_data(uart_data)
    );
    assign fold = ^{pc_out, halted, halt_cause, tohost_we, tohost_data,
                    uart_we, uart_data};
`endif

    always_ff @(posedge clk) begin
        out <= fold;
    end

endmodule

`default_nettype wire
