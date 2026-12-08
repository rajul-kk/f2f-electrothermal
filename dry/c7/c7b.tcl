# C7b: PDNSim on c5's backside grid (c7b_def.py's LEF, DEF and setup). env: KIT (MATRIX_A5_CFET_base), CASE, OUT.
read_lef $::env(KIT)/lef/gtA5_cfet.tlef
read_lef $::env(CASE)/load.lef
read_def $::env(CASE)/grid.def
source $::env(CASE)/setup.tcl
set tech [ord::get_db_tech]
foreach l {BSM3 BSM2 BSM1 BPR M0} {
  set t [$tech findLayer $l]
  puts "LAYER $l backside [$t isBackside] res [$t getResistance]"
}
foreach {side l} [list frontside [$tech firstFrontsideRoutingLayer] backside [$tech firstBacksideRoutingLayer]] {
  puts "FIRST $side [expr {$l eq "NULL" ? "none" : [$l getName]}]"
}
set_debug_level PSM resistance 1
set block [ord::get_db_block]
foreach net {VDD VSS} {
  set n [$block findNet $net]
  puts "NET $net bterms [llength [$n getBTerms]] iterms [llength [$n getITerms]] swires [llength [$n getSWires]]"
  analyze_power_grid -net $net -voltage_file $::env(OUT)/v_$net.csv -error_file $::env(OUT)/err_$net.rpt
  write_pg_spice -net $net $::env(OUT)/pg_$net.sp
}
puts "DBU [$tech getDbUnitsPerMicron]"
puts "C7B DONE"
