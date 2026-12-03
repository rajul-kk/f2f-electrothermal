# Explore 9: C3 on one fixed path (base worst setup path), derating bottom cells, then upper cells, by 1.10.
set S /stage
read_db $S/6_final.odb
set block [ord::get_db_block]
foreach inst [$block getInsts] {
  set m [[$inst getMaster] getName]
  if {[string match *_bottom $m]} { set p BOT } else { set p TOP }
  foreach it [$inst getITerms] {
    set sig [[$it getMTerm] getSigType]
    if {$sig eq "POWER"} { $it connect [$block findNet ${p}_VDD] } elseif {$sig eq "GROUND"} { $it connect [$block findNet ${p}_VSS] }
  }
}
foreach lib [lsort [glob $S/libs/*.lib]] { read_liberty $lib }
read_sdc $S/6_final.sdc
read_spef $S/6_final.spef
set_propagated_clock [all_clocks]
set p [lindex [find_timing_paths -path_delay max -from [all_registers -clock_pins] -to [all_registers -data_pins] -group_path_count 1] 0]
set from [get_property $p startpoint]
set to [get_property $p endpoint]
puts "FIXED from=[get_full_name $from] to=[get_full_name $to] slack=[get_property $p slack]"
proc fixed {tag} {
  global from to
  puts "== PATH $tag"
  report_checks -path_delay max -from $from -to $to -fields {input_pin} -digits 4
}
proc slack {tag} {
  global from to
  set q [lindex [find_timing_paths -path_delay max -from $from -to $to] 0]
  puts "SLACK $tag path=[get_property $q slack] wns=[sta::worst_slack_cmd max]"
  report_clock_min_period
}
slack base
foreach {tag tier edges} {botL bottom -late botEL bottom {-early -late} upL upper -late upEL upper {-early -late} allEL * {-early -late}} {
  set cells [get_cells -filter "ref_name =~ *_$tier"]
  if {$tier eq "*"} { set cells [get_cells *] }
  foreach e $edges { set_timing_derate -cell_delay $e 1.10 $cells }
  fixed $tag
  slack $tag
  unset_timing_derate
}
puts EXPLORE10_DONE
