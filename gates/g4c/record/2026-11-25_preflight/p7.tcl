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
puts "== D bterms"; report_power -digits 8
report_activity_annotation
read_vcd -scope tb/dut /vcd/w000.vcd
puts "== E revcd"; report_power -digits 8
