# Explore 1: load the folded design, count tier masters, rebuild PG by master suffix, check the four PG nets.
set S /stage
read_db $S/6_final.odb
foreach lib [lsort [glob $S/libs/*.lib]] { read_liberty $lib }
read_sdc $S/6_final.sdc
read_spef $S/6_final.spef
set block [ord::get_db_block]
set nets {}
foreach n {BOT_VDD BOT_VSS TOP_VDD TOP_VSS} {
  set net [$block findNet $n]
  puts "NET $n exists=[expr {$net ne "NULL"}] special=[$net isSpecial] iterms=[llength [$net getITerms]] swires=[llength [$net getSWires]]"
  dict set nets $n $net
}
set cnt [dict create bottom 0 upper 0 other 0 filler 0]
set other_masters [dict create]
foreach inst [$block getInsts] {
  set m [[$inst getMaster] getName]
  set type [[$inst getMaster] getType]
  if {[string match *_bottom $m]} { set tier bottom } elseif {[string match *_upper $m]} { set tier upper } else {
    dict incr cnt other; dict incr other_masters "$m $type"; continue }
  if {[string match FILL* $m] || [string match TAPCELL* $m] || [string match DECAP* $m]} { dict incr cnt filler }
  dict incr cnt $tier
}
puts "COUNTS $cnt"
puts "OTHER_MASTERS $other_masters"
# Rebuild: every POWER/GROUND iterm by master suffix.
set conn [dict create]
foreach inst [$block getInsts] {
  set m [[$inst getMaster] getName]
  if {[string match *_bottom $m]} { set p BOT } elseif {[string match *_upper $m]} { set p TOP } else { continue }
  foreach it [$inst getITerms] {
    set sig [[$it getMTerm] getSigType]
    if {$sig eq "POWER"} { set n ${p}_VDD } elseif {$sig eq "GROUND"} { set n ${p}_VSS } else { continue }
    set net [dict get $nets $n]
    set old [$it getNet]
    if {$old ne "NULL" && [$old getName] ne $n} { puts "WARN $inst [$inst getName] pin [[$it getMTerm] getName] on [$old getName]" }
    $it connect $net
    dict incr conn $n
  }
}
puts "CONNECTED $conn"
foreach n {BOT_VDD BOT_VSS TOP_VDD TOP_VSS} { puts "AFTER $n iterms=[llength [[dict get $nets $n] getITerms]]" }
foreach n {BOT_VDD BOT_VSS TOP_VDD TOP_VSS} {
  if {[catch {check_power_grid -net $n -error_file /out/check_$n.rpt} e]} { puts "CHECK_ERR $n $e" } else { puts "CHECK_OK $n $e" }
}
# Tech layers: names and resistance, to plan per-tier scaling.
foreach layer [[ord::get_db_tech] getLayers] {
  puts "LAYER [$layer getName] type=[$layer getType] res=[$layer getResistance]"
}
puts EXPLORE1_DONE
