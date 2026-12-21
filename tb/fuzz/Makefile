# tb/fuzz/Makefile
#
# Random differential testing. Same harness for both cores; pick one
# with TOPLEVEL=top (single-cycle) or TOPLEVEL=top_pipeline (default).
# Each top gets its own build directory, otherwise switching TOPLEVEL
# would silently reuse the other core's compiled simulator.
#
# Knobs (environment): FUZZ_N programs per run (default 200),
# FUZZ_SEED first seed (default 1).

REPO_ROOT := $(abspath $(CURDIR)/../..)
RTL_DIR   := $(REPO_ROOT)/rtl

SIM       ?= verilator
TOPLEVEL_LANG ?= verilog
TOPLEVEL  ?= top_pipeline
SIM_BUILD := sim_build_$(TOPLEVEL)
EXTRA_ARGS += -I$(RTL_DIR)

VERILOG_SOURCES := \
	$(RTL_DIR)/pkg/riscv_pkg.sv \
	$(RTL_DIR)/pc_register.sv \
	$(RTL_DIR)/instr_memory.sv \
	$(RTL_DIR)/reg_file.sv \
	$(RTL_DIR)/alu.sv \
	$(RTL_DIR)/imm_gen.sv \
	$(RTL_DIR)/decoder.sv \
	$(RTL_DIR)/branch_unit.sv \
	$(RTL_DIR)/data_memory.sv \
	$(RTL_DIR)/if_id_reg.sv \
	$(RTL_DIR)/id_ex_reg.sv \
	$(RTL_DIR)/ex_mem_reg.sv \
	$(RTL_DIR)/mem_wb_reg.sv \
	$(RTL_DIR)/forwarding_unit.sv \
	$(RTL_DIR)/hazard_unit.sv \
	$(RTL_DIR)/top.sv \
	$(RTL_DIR)/top_pipeline.sv

MODULE := test_fuzz

include $(shell cocotb-config --makefiles)/Makefile.sim
