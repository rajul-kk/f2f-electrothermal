# Explore 3: master-suffix PG rebuild + one BTerm per PG net with pins on its top-layer stripes; PDNSim on 4 nets.
set S /stage
read_db $S/6_final.odb
foreach lib [lsort [glob $S/libs/*.lib]] { read_liberty $lib }
read_sdc $S/6_final.sdc
read_spef $S/6_final.spef
set block [ord::get_db_block]
foreach inst [$block getInsts] {
  set m [[$inst getMaster] getName]
  if {[string match *_bottom $m]} { set p BOT } elseif {[string match *_upper $m]} { set p TOP } else { error "untiered $m" }
  foreach it [$inst getITerms] {
    set sig [[$it getMTerm] getSigType]
    if {$sig eq "POWER"} { $it connect [$block findNet ${p}_VDD] } elseif {$sig eq "GROUND"} { $it connect [$block findNet ${p}_VSS] }
  }
}
foreach {n top} {BOT_VDD M6 BOT_VSS M6 TOP_VDD M6_m TOP_VSS M6_m} {
  set net [$block findNet $n]
  set bt [odb::dbBTerm_create $net $n]
  $bt setSigType [expr {[string match *VDD $n] ? "POWER" : "GROUND"}]
  $bt setIoType INOUT
  set bp [odb::dbBPin_create $bt]
  set k 0
  foreach sw [$net getSWires] {
    foreach w [$sw getWires] {
      if {[$w isVia] || [[$w getTechLayer] getName] ne $top} continue
      odb::dbBox_create $bp [$w getTechLayer] [$w xMin] [$w yMin] [$w xMax] [$w yMax]
      incr k
    }
  }
  $bp setPlacementStatus FIRM
  puts "BTERM $n layer=$top boxes=$k"
}
set reg_pins [get_pins -of_objects [all_registers] -filter "direction == output"]
set_power_activity -input -activity 0.2 -duty 0.5
set_power_activity -pins $reg_pins -activity 0.2 -duty 0.5
report_power -digits 8
foreach n {BOT_VDD TOP_VDD} { set_pdnsim_net_voltage -net $n -voltage 0.70 }
foreach n {BOT_VSS TOP_VSS} { set_pdnsim_net_voltage -net $n -voltage 0.0 }
foreach n {BOT_VDD BOT_VSS TOP_VDD TOP_VSS} {
  if {[catch {check_power_grid -net $n -error_file /out/check_$n.rpt} e]} { puts "CHECK_ERR $n $e" } else { puts "CHECK_OK $n" }
}
foreach st {FULL BUMPS} {
  foreach n {BOT_VDD BOT_VSS TOP_VDD TOP_VSS} {
    puts "== IR $st $n"
    if {[catch {analyze_power_grid -net $n -source_type $st -voltage_file /out/v_${st}_$n.csv -error_file /out/err_${st}_$n.rpt} e]} {
      puts "IR_ERR $st $n $e"
    }
  }
}
puts EXPLORE3_DONE
