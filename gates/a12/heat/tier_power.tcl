# Vectorless OpenSTA power of every cell in tpu's partition netlist (M2n dry 1p10, the netlist TritonPart labels),
# at ASAP7 RVT TT. G72's vcd_power.tcl (OpenTSense) without the layout: no SPEF, wire load from the netlist only.
# Run in the pinned ORFS image: openroad -no_init -exit tier_power.tcl ; env NETLIST, SDC
set L /OpenROAD-flow-scripts/flow/platforms/asap7/lib/NLDM
set F /OpenROAD-flow-scripts/flow/platforms/asap7/lef
read_lef $F/asap7_tech_1x_201209.lef
read_lef $F/asap7sc7p5t_28_R_1x_220121a.lef
foreach fam {AO INVBUF OA SIMPLE} { read_liberty [lindex [lsort [glob $L/asap7sc7p5t_${fam}_RVT_TT_nldm_2*.lib.gz]] 0] }
read_liberty [lindex [lsort [glob $L/asap7sc7p5t_SEQ_RVT_TT_nldm_2*.lib]] 0]
read_verilog $::env(NETLIST)
link_design tpu
read_sdc $::env(SDC)
report_power -digits 8
report_power -instances [get_cells *] -digits 8
