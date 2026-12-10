#!/bin/bash
# Runs M2i's G4c TT step at 2.5x power density on G1b then M2g (same code, same settings); M2g reads the completed G3 run g3_m2g_b.
cd /d/Work/open3d-thermal || exit 2
export PYTHONPATH=D:/Work/FYP-search/fyp/opentsense
python -B gates/m2/m2i/run_m2i_g4c.py --layout g1b --power-scale 2.5 --out gates/m2/m2i/runs/g4c_g1b_tt_x2.5; a=$?
echo "g1b rc=$a"
python -B gates/m2/m2i/run_m2i_g4c.py --layout m2g --power-scale 2.5 --m2g-g3-dir gates/m2/m2i/runs/g3_m2g_b --out gates/m2/m2i/runs/g4c_m2g_tt_x2.5; b=$?
echo "m2g rc=$b"
[ $a -eq 0 ] && [ $b -eq 0 ]
