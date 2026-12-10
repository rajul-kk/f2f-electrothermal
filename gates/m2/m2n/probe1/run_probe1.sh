#!/bin/bash
# M2n Probe 1 (feasibility, no bar; gates/m2/m2n/draft.md section 3; owner decision 19): one Kaggle CPU session runs
# Pin-3D's OpenROAD 3D flow on tpu, jpeg and swerv_wrapper (in that order) with S8's direct view and M2g's split-off
# setting, and stops each after the 3D power grid (ord-3d-pdn-only: synthesis, 2D partition, 3D views, floorplan, IO,
# split, macro placement, PDN). It measures what each design costs to get there and whether it gets there: per-stage
# wall time and peak memory come from Pin-3D's own logs (summarize.py); machine memory from rs_lib.sh's memory.log.
# Not measured here: placement, CTS and routing (Probe 2). Set G1_RUN_ID (m2n-probe1-v1-r<n>) in the notebook.
set -uo pipefail

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd) || exit 2
bundle=$script_dir
if [[ ! ${G1_RUN_ID:-} =~ ^m2n-probe1-v1-r[0-9]+$ ]]; then
    printf '%s\n' 'Set a distinct G1_RUN_ID, for example m2n-probe1-v1-r1.' >&2
    exit 2
fi
DESIGNS=(tpu jpeg swerv_wrapper)
declare -A CAP_S=([tpu]=${CAP_TPU_S:-14400} [jpeg]=${CAP_JPEG_S:-10800} [swerv_wrapper]=${CAP_SWERV_S:-10800})

OUT=/kaggle/working
B=/tmp/rs
BUDGET_S=39600
TAR_RESERVE_S=1800
R=$OUT/record
if [[ -e "$OUT/flow_results.tgz" ]] || ! mkdir "$R"; then
    printf '%s\n' 'Probe 1 requires a fresh Kaggle output directory.' >&2
    exit 2
fi
printf '%s\n' "$G1_RUN_ID" > "$R/run_id.txt" || exit 2
if [[ $(nproc) != 4 ]] || ! mkdir "$B"; then
    printf '%s\n' 'Probe 1 requires four available CPU threads and a fresh /tmp/rs.' | tee "$R/preflight_error.txt" >&2
    exit 2
fi
# Hashes from dry/rs/record/2026-11-20_s8_v1/script.sha256 (as run_m2j.sh).
if ! printf '%s\n' \
    '43bddc33bf472264c177e2295fd810deaa7f908d143f0afb08108cbcb3920522  rs_lib.sh' \
    'ee3ca9c1241ed36f9170bd3761009cb7712c344da79d7e5f21f42a4860a9a950  add_layers.py' \
    | (cd -- "$bundle" && sha256sum -c -) > "$R/sidecars_check.txt" 2>&1; then
    cat "$R/sidecars_check.txt" >&2
    exit 2
fi
sha256sum -- "$script_dir/run_probe1.sh" "$bundle/rs_lib.sh" "$bundle/add_layers.py" > "$R/script.sha256" || exit 2
source "$bundle/rs_lib.sh" || exit 2

# Each design runs under the smaller of its own cap and the session's remaining budget (rs_lib.sh's step() asks left()).
CAP_END=0
left() {
    local now l; now=$(date +%s)
    l=$(( BUDGET_S - TAR_RESERVE_S - (now - T0) ))
    (( CAP_END > 0 && CAP_END - now < l )) && l=$(( CAP_END - now ))
    echo "$l"
}

# rs_lib.sh's save_flow with the archive written under a temporary name and kept only if tar succeeds, so a timeout or
# a full disk leaves no truncated archive that looks complete; a failed log copy is named in record_copy_failed.txt,
# which the seal then covers.
save_flow() {
    local d parts=() trc
    for d in logs reports run_logs; do
        [[ -d "$B/pin3d/$d" ]] || continue
        cp -r "$B/pin3d/$d" "$R/flow_$d" || echo "flow_$d copy failed" >> "$R/record_copy_failed.txt"
    done
    for d in results objects; do [[ -d "$B/pin3d/$d" ]] && parts+=("$d"); done
    (( ${#parts[@]} )) || return 0
    timeout -k 30 $(( TAR_RESERVE_S - 300 )) tar -czf "$OUT/flow_results.tgz.partial" -C "$B/pin3d" "${parts[@]}"
    trc=$?
    log "results tar rc=$trc"
    if (( trc == 0 )); then
        mv -- "$OUT/flow_results.tgz.partial" "$OUT/flow_results.tgz" \
            && (cd -- "$OUT" && sha256sum -- flow_results.tgz) > "$R/flow_results.sha256"
    else
        rm -f -- "$OUT/flow_results.tgz.partial"
    fi
}

finish_probe() {
    local rc=$1
    trap - EXIT
    finish_common "$rc"
    # Seal every record file (the measurements stand without the archive; flow_results.sha256 is among them when the
    # archive was written), so the download check can tell a complete record.
    { printf 'Probe 1 record complete: %s\n' "$G1_RUN_ID" \
        && (cd -- "$OUT" && find record -type f ! -name 'complete.txt*' -print0 | LC_ALL=C sort -z \
            | xargs -0 sha256sum --); } > "$R/complete.txt.partial" && mv -- "$R/complete.txt.partial" "$R/complete.txt"
    exit "$rc"
}

lscpu > "$R/cpu.txt" || exit 2
session_start
trap 'finish_probe $?' EXIT
step add_layers python3 "$bundle/add_layers.py" "$B/pin3d" --view direct --config || exit 1
cp -- "$B/pin3d/platforms/asap7_3D/config.mk" "$R/asap7_3D_config.mk" || exit 1
printf '%s\n' 'e331a03addecde361252cb46d6a0bc4333559a1416270062762eba79bb5f40c5  asap7_3D_config.mk' \
    | (cd -- "$R" && sha256sum -c -) > "$R/patched_config_check.txt" 2>&1 \
    || { log 'Patched platform config differs from S8'; exit 2; }
# Probe patches to the Pin-3D tree, each checked to hit exactly once and listed in probe_patches.txt:
#  - the launcher stops after its PDN stage (51a19d6: test/openroad/ORD_3D_NEW_FLOW.sh);
#  - TritonPart runs under TIME_CMD like every other stage, so its time and peak memory are logged;
#  - a failed pdngen fails the stage (Pin-3D prints it and goes on), then probe1_pdn_check.tcl records the tier's
#    counts and power-grid checks;
#  - the macro PDN grids the platform leaves commented out are enabled (draft section 3: swerv_wrapper under its
#    intended macro-grid configuration; designs without macros skip it, pdn_macro_utils.tcl:144).
P=$B/pin3d
patch_once() {   # FILE OLD NEW: replace the one whole line OLD with NEW
    [[ $(grep -c -x -F -- "$2" "$1") == 1 ]] || { log "Probe 1: patch line not found once in $1: $2"; return 1; }
    OLD=$2 NEW=$3 perl -i -pe 'chomp; $_ = $_ eq $ENV{OLD} ? $ENV{NEW} : $_; $_ .= "\n"' "$1" \
        && printf '%s\n  - %s\n  + %s\n' "${1#"$P"/}" "$2" "$3" >> "$R/probe_patches.txt"
}
patch_once "$P/test/openroad/ORD_3D_NEW_FLOW.sh" '  run_make ord-3d-pdn-only' \
    '  run_make ord-3d-pdn-only; echo "[run] Probe 1 stop after ord-3d-pdn-only"; exit 0' || exit 2
patch_once "$P/Makefile" \
    '	$(call _run_with_tmp_log,$(LOG_DIR)/2_tritonpart.log,$(OPENROAD_CMD) $(OPENROAD_SCRIPTS_DIR)/tier_partition.tcl)' \
    '	$(call _run_with_tmp_log,$(LOG_DIR)/2_tritonpart.log,$(TIME_CMD) $(OPENROAD_CMD) $(OPENROAD_SCRIPTS_DIR)/tier_partition.tcl)' \
    || exit 2
for tier in upper bottom; do
    f=$P/scripts_openroad/pdn_only_$tier.tcl
    patch_once "$f" "  puts \"$tier PDN failed: \$error_message\"" "  puts \"$tier PDN failed: \$error_message\"; exit 1" \
        || exit 2
    patch_once "$f" 'handoff_write_stage_outputs $stage_paths \' \
        "set ::probe1_tier $tier; source \$::env(PROBE1_PDN_TCL)
handoff_write_stage_outputs \$stage_paths \\" || exit 2
done
for g in "$P"/platforms/asap7_3D/openRoad/pdn/grid_strategy-M1-M2-M5-M6.{bottom,upper}.tcl; do
    n=$(grep -c '^# pin3d_add_macro_grids \\$' "$g")
    [[ $n == 1 ]] || { log "Probe 1: macro-grid block not found once in $g"; exit 2; }
    sed -i '/^# pin3d_add_macro_grids \\$/,/^#   -connect_layers /s/^# \{0,1\}//' "$g" || exit 2
    sed -n '/^pin3d_add_macro_grids \\$/,/^  -connect_layers /p' "$g" | sed "s|^|${g#"$P"/}: |" >> "$R/probe_patches.txt"
done
# Per tier, in the PDN stage's database (each tier's view holds the other tier's macros as covers): the active tier's
# standard-cell and macro counts (tier from the master suffix, as pdn_macro_utils.tcl:16 reads it), nets with pins on
# both tiers, then the tier's power checks. OpenROAD's check_power_grid only proves the grid's own shapes connect (a
# cell moved off the rails still passed it on M2j's Ibex database), so every macro power/ground pin is also checked
# directly: bound to the tier's supply net (VDD or VSS by pin type), and that net has a via on the pin's layer
# overlapping one of the pin's own rectangles (the macro grid's M4-M6 connection lands there). It does not follow the
# via stack up to the M6 strap. A failing check is recorded, not fatal; summarize.py reports it.
export PROBE1_PDN_TCL=$B/probe1_pdn_check.tcl
cat > "$PROBE1_PDN_TCL" <<'TCL'
proc probe1_place {inst x0 y0 x1 y1} {
  # master rectangle -> placed rectangle (DEF orientations; the instance box's lower-left is the placed origin)
  set m [$inst getMaster]; set w [$m getWidth]; set h [$m getHeight]
  set bb [$inst getBBox]; set ox [$bb xMin]; set oy [$bb yMin]
  switch -- [$inst getOrient] {
    R0     { set r [list $x0 $y0 $x1 $y1] }
    MX     { set r [list $x0 [expr {$h-$y1}] $x1 [expr {$h-$y0}]] }
    MY     { set r [list [expr {$w-$x1}] $y0 [expr {$w-$x0}] $y1] }
    R180   { set r [list [expr {$w-$x1}] [expr {$h-$y1}] [expr {$w-$x0}] [expr {$h-$y0}]] }
    R90    { set r [list [expr {$h-$y1}] $x0 [expr {$h-$y0}] $x1] }
    R270   { set r [list $y0 [expr {$w-$x1}] $y1 [expr {$w-$x0}]] }
    MXR90  { set r [list $y0 $x0 $y1 $x1] }
    MYR90  { set r [list [expr {$h-$y1}] [expr {$w-$x1}] [expr {$h-$y0}] [expr {$w-$x0}]] }
  }
  lassign $r a b c d
  list [expr {$ox+$a}] [expr {$oy+$b}] [expr {$ox+$c}] [expr {$oy+$d}]
}
if {[catch {
  set tier $::probe1_tier
  set block [ord::get_db_block]
  set p [expr {$tier eq "upper" ? "TOP" : "BOT"}]
  set std 0; set macro 0; set covers 0
  set pins {}; set macro_boxes {}
  set no_net {}; set wrong_net {}
  foreach inst [$block getInsts] {
    set type [[$inst getMaster] getType]
    if {[string match COVER* $type]} { incr covers; continue }
    if {[pin3d_pdn_macro_tier_of_inst $inst] ne $tier} { continue }
    if {$type ne "BLOCK"} { incr std; continue }
    incr macro
    set bb [$inst getBBox]; lappend macro_boxes [list [$bb xMin] [$bb yMin] [$bb xMax] [$bb yMax]]
    foreach it [$inst getITerms] {
      set mt [$it getMTerm]
      if {[$mt getSigType] ni {POWER GROUND}} { continue }
      set name "[$inst getName]/[$mt getName]"
      set want [expr {[$mt getSigType] eq "POWER" ? "${p}_VDD" : "${p}_VSS"}]
      if {[$it getNet] eq "NULL"} { lappend no_net $name } elseif {[[$it getNet] getName] ne $want} { lappend wrong_net $name }
      set rects {}
      foreach mp [$mt getMPins] {
        foreach g [$mp getGeometry] {
          if {[$g getTechLayer] eq "NULL"} { continue }
          lappend rects [list [[$g getTechLayer] getName] {*}[probe1_place $inst [$g xMin] [$g yMin] [$g xMax] [$g yMax]]]
        }
      }
      dict lappend pins $want [list $name $rects]
    }
  }
  set cross 0
  foreach net [$block getNets] {
    if {[$net getSigType] in {POWER GROUND}} { continue }
    set seen {}
    foreach it [$net getITerms] { dict set seen [pin3d_pdn_macro_tier_of_inst [$it getInst]] 1 }
    if {[dict exists $seen upper] && [dict exists $seen bottom]} { incr cross }
  }
  puts "PROBE1 counts $tier std=$std macro=$macro covers=$covers cross_tier_nets=$cross"
  set total 0; set landed {}
  dict for {net_name plist} $pins {
    incr total [llength $plist]
    set net [$block findNet $net_name]
    set vias {}
    foreach sw [expr {$net eq "NULL" ? {} : [$net getSWires]}] {
      foreach box [$sw getWires] {
        if {![$box isVia]} { continue }
        set x0 [$box xMin]; set y0 [$box yMin]; set x1 [$box xMax]; set y1 [$box yMax]
        set over 0
        foreach mb $macro_boxes {
          lassign $mb a b c d
          if {$x0 < $c && $x1 > $a && $y0 < $d && $y1 > $b} { set over 1; break }
        }
        if {!$over} { continue }
        set v [$box getBlockVia]
        if {$v eq "NULL"} { set v [$box getTechVia] }
        if {$v eq "NULL"} { continue }
        lappend vias [list [[$v getBottomLayer] getName] [[$v getTopLayer] getName] $x0 $y0 $x1 $y1]
      }
    }
    foreach pin $plist {
      lassign $pin name rects
      foreach via $vias {
        lassign $via l1 l2 x0 y0 x1 y1
        foreach r $rects {
          lassign $r l a b c d
          if {($l eq $l1 || $l eq $l2) && $x0 < $c && $x1 > $a && $y0 < $d && $y1 > $b} { dict set landed $name 1; break }
        }
        if {[dict exists $landed $name]} { break }
      }
    }
  }
  set no_via {}
  dict for {net_name plist} $pins { foreach pin $plist { if {![dict exists $landed [lindex $pin 0]]} { lappend no_via [lindex $pin 0] } } }
  puts "PROBE1 macro_pg $tier pins=$total no_net=[llength $no_net] wrong_net=[llength $wrong_net] no_via=[llength $no_via] [lrange [concat $no_via $wrong_net $no_net] 0 19]"
  set opts {-floorplanning}
  if {![catch {info body check_power_grid} body] && [string first dont_require_terminals $body] >= 0} {
    lappend opts -dont_require_terminals
  }
  foreach net [list ${p}_VDD ${p}_VSS] {
    if {[catch {check_power_grid -net $net {*}$opts} res]} {
      puts "PROBE1 pg_check $tier $net FAIL ($opts) [string map {\n { }} $res]"
    } elseif {$res eq "0"} {
      puts "PROBE1 pg_check $tier $net FAIL ($opts) returned 0"
    } else {
      puts "PROBE1 pg_check $tier $net PASS ($opts)"
    }
  }
} err]} { puts "PROBE1 check_error [string map {\n { }} $err]" }
TCL
cp -- "$PROBE1_PDN_TCL" "$R/probe1_pdn_check.tcl" || exit 1
export PIN3D_SPLIT_NET_FLOW=off   # as M2f/M2g
export PAR_BAL_ITERATION=2        # draft section 3: two balance points (Pin-3D's default sweep is 11)
log "Probe 1 ($G1_RUN_ID): S8 direct view; stop after ord-3d-pdn-only; PIN3D_SPLIT_NET_FLOW=$PIN3D_SPLIT_NET_FLOW; PAR_BAL_ITERATION=$PAR_BAL_ITERATION; designs ${DESIGNS[*]}"
failed=0
for d in "${DESIGNS[@]}"; do
    CAP_END=$(( $(date +%s) + CAP_S[$d] ))
    log "Probe 1: $d (cap ${CAP_S[$d]} s)"
    run_case "$d" asap7_3D || failed=$((failed + 1))
    CAP_END=0
done
log "Probe 1: $failed of ${#DESIGNS[@]} designs failed"
exit 0   # a design that fails is a finding, not a session failure; summarize.py reports each
