set S /stage
read_db $S/6_final.odb
set block [ord::get_db_block]
set tech [ord::get_db_tech]
foreach inst [$block getInsts] {
  set m [[$inst getMaster] getName]
  if {[string match *_bottom $m]} { set p BOT } elseif {[string match *_upper $m]} { set p TOP } else { error "untiered master $m" }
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
  set nbox 0
  foreach sw [$net getSWires] { foreach w [$sw getWires] {
    if {![$w isVia] && [[$w getTechLayer] getName] eq $top} {
      odb::dbBox_create $bp [$w getTechLayer] [$w xMin] [$w yMin] [$w xMax] [$w yMax]; incr nbox
    }
  } }
  $bp setPlacementStatus FIRM
  puts "BTERM $n boxes=$nbox"
}
foreach lib [lsort [glob $S/libs/*.lib]] { read_liberty $lib }
read_sdc $S/6_final.sdc
read_spef $S/6_final.spef
set reg_pins [get_pins -of_objects [all_registers] -filter "direction == output"]
set_power_activity -input -activity 0.2 -duty 0.5
set_power_activity -pins $reg_pins -activity 0.2 -duty 0.5
puts "ACTIVITY vectorless 0.2 0.5"

puts "== POWER"
report_power -digits 8
set die [$block getDieArea]
puts "DIE [$die xMin] [$die yMin] [$die xMax] [$die yMax] DBU [$tech getDbUnitsPerMicron]"
foreach {n v} {BOT_VDD 0.7 BOT_VSS 0.0 TOP_VDD 0.7 TOP_VSS 0.0} { set_pdnsim_net_voltage -net $n -voltage $v }
foreach n {BOT_VDD BOT_VSS TOP_VDD TOP_VSS} {
  puts "== IR $n"
  analyze_power_grid -net $n -source_type FULL -voltage_file /out/v_$n.csv
  write_pg_spice -net $n /out/pg_$n.sp
}
puts "G4C_STATE_DONE"
