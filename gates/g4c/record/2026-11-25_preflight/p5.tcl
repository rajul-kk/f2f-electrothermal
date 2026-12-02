# Explore 5 (crc32/w000 VCD): C1 power, per-tier cell derate (C3), net-object derate, per-tier layer R (C2), resets.
set S /stage
read_db $S/6_final.odb
foreach lib [lsort [glob $S/libs/*.lib]] { read_liberty $lib }
read_sdc $S/6_final.sdc
read_spef $S/6_final.spef
set block [ord::get_db_block]
foreach inst [$block getInsts] {
  set m [[$inst getMaster] getName]
  if {[string match *_bottom $m]} { set p BOT } else { set p TOP }
  foreach it [$inst getITerms] {
    set sig [[$it getMTerm] getSigType]
    if {$sig eq "POWER"} { $it connect [$block findNet ${p}_VDD] } elseif {$sig eq "GROUND"} { $it connect [$block findNet ${p}_VSS] }
  }
}
foreach {n top} {BOT_VDD M6 BOT_VSS M6 TOP_VDD M6_m TOP_VSS M6_m} {
  set net [$block findNet $n]
  set bt [odb::dbBTerm_create $net $n]
  $bt setSigType [expr {[string match *VDD $n] ? "POWER" : "GROUND"}]
  set bp [odb::dbBPin_create $bt]
  foreach sw [$net getSWires] { foreach w [$sw getWires] {
    if {![$w isVia] && [[$w getTechLayer] getName] eq $top} { odb::dbBox_create $bp [$w getTechLayer] [$w xMin] [$w yMin] [$w xMax] [$w yMax] }
  } }
  $bp setPlacementStatus FIRM
}
read_vcd -scope tb/dut /vcd/w000.vcd
report_activity_annotation
puts "== C1 POWER"
report_power -digits 8
set_propagated_clock [all_clocks]
proc timing {tag} {
  puts "== TIMING $tag"
  report_worst_slack -max -digits 4
  report_tns -digits 4
  catch {report_clock_min_period} e; puts "MINPER $e"
}
timing base
puts "== PATH base"
report_checks -path_delay max -fields {input_pin} -digits 4
set bot_cells [get_cells -filter "ref_name =~ *_bottom"]
set up_cells [get_cells -filter "ref_name =~ *_upper"]
puts "CELLS bottom=[llength $bot_cells] upper=[llength $up_cells]"
if {[catch {set_timing_derate -cell_delay -late 1.10 $bot_cells} e]} { puts "DERATE_CELLS_ERR $e" } else { puts "DERATE_CELLS_OK" }
timing bot110
puts "== PATH bot110"
report_checks -path_delay max -fields {input_pin} -digits 4
reset_timing_derate
timing reset
# Net objects: are per-net derates accepted?
set some_nets [lrange [get_nets *] 0 99]
if {[catch {set_timing_derate -net_delay -late 1.10 $some_nets} e]} { puts "DERATE_NETS_ERR $e" } else { puts "DERATE_NETS_OK" }
reset_timing_derate
# Per-tier layer resistance and PDNSim.
foreach n {BOT_VDD TOP_VDD} { set_pdnsim_net_voltage -net $n -voltage 0.70 }
foreach n {BOT_VSS TOP_VSS} { set_pdnsim_net_voltage -net $n -voltage 0.0 }
set bot_layers {M1 V1 M2 V2 M3 V3 M4 V4 M5 V5 M6 V6 M7}
set top_layers {M1_m V1_m M2_m V2_m M3_m V3_m M4_m V4_m M5_m V5_m M6_m V1_add M2_add V2_add M3_add}
set tech [ord::get_db_tech]
set r0 [dict create]
foreach l [concat $bot_layers $top_layers hb_layer] { dict set r0 $l [[$tech findLayer $l] getResistance] }
proc scale {layers f} { global tech r0; foreach l $layers { [$tech findLayer $l] setResistance [expr {[dict get $r0 $l] * $f}] } }
proc ir {tag} {
  foreach n {BOT_VDD BOT_VSS TOP_VDD TOP_VSS} {
    puts "== IR $tag $n"
    analyze_power_grid -net $n -source_type FULL -voltage_file /out/v_${tag}_$n.csv
  }
}
ir base
scale $bot_layers 2.0
ir bot2
scale $bot_layers 1.0
scale $top_layers 2.0
ir top2
scale $top_layers 1.0
ir restored
puts EXPLORE5_DONE
