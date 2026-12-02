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
fixed base
puts "== MINPER base"
report_clock_min_period
set_timing_derate -cell_delay -late 1.10 [get_cells -filter "ref_name =~ *_bottom"]
fixed bot110
unset_timing_derate
set_timing_derate -cell_delay -late 1.10 [get_cells -filter "ref_name =~ *_upper"]
fixed up110
unset_timing_derate
fixed reset
puts EXPLORE9_DONE
