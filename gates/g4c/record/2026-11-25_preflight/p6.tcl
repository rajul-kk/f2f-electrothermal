set S /stage
read_db $S/6_final.odb
foreach lib [lsort [glob $S/libs/*.lib]] { read_liberty $lib }
read_sdc $S/6_final.sdc
read_spef $S/6_final.spef
read_vcd -scope tb/dut /vcd/w000.vcd
puts "== A plain"; report_power -digits 8
set block [ord::get_db_block]
foreach inst [$block getInsts] {
  set m [[$inst getMaster] getName]
  if {[string match *_bottom $m]} { set p BOT } else { set p TOP }
  foreach it [$inst getITerms] {
    set sig [[$it getMTerm] getSigType]
    if {$sig eq "POWER"} { $it connect [$block findNet ${p}_VDD] } elseif {$sig eq "GROUND"} { $it connect [$block findNet ${p}_VSS] }
  }
}
puts "== B pg"; report_power -digits 8
set_propagated_clock [all_clocks]
puts "== C propagated"; report_power -digits 8
