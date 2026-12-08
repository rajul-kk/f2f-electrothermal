## Validity checks (dry, no bars)

| Check | Result |
|---|---|
| 1. 1-D thermal max abs rel diff | 0.0276% |
| 2a. PACT D4 symmetry max abs K | 1.964e-09 K |
| 2b. 3D-ICE direct vs R (fs_kbeol1.2) | off-wedge 0.0000 K, hotspot 0.0005 K |
| 2b. 3D-ICE direct vs R (bs_kbeol1.2_tc50_kbs71) | off-wedge 0.0000 K, hotspot 0.0005 K |
| 3. Direct SPICE re-solve | uniform max diff 2.66e-11 V; spatial/uniform {'VDD': 1.0097, 'VSS': 1.0096} |
| 4. PACT vs 3D-ICE max rel gaps (MATRIX-A5 PDNs) | {'peak_rise': 0.0059410733261923, 'worst_ir': 0.0003255507030295127, 's_crit_thermal': 0.007664963777976466, 's_crit_from_nominal': 0.007664963777976466} |
| 5. 1-tile checks | thermal rel -3.71e-08; coupled T/V res 1.71e-13 K / 1.11e-16 V |

## Frontside vs backside (arm=1.0, MATRIX-A5 PDNs, PACT / 3D-ICE)

| Stack | Solver | Workload | Vt | Amb (K) | PDN | Status | Peak T (K) | Worst IR sum (mV) | s_crit (th) | s_crit_from_nominal | Mode | BS/FS IR | BS/FS s_crit |
|---|---|---|---|---:|---|---|---:|---:|---:|---:|---|---:|---:|
| fs_kbeol0.6 | pact | uniform | svt | 300.00 | area_L50_p20 | converged | 313.96 | 0.455 | 223.6 | 223.6 | thermal_runaway | - | - |
| fs_kbeol0.6 | pact | uniform | svt | 358.15 | area_L50_p20 | converged | 372.69 | 0.576 | 12.1 | 12.1 | thermal_runaway | - | - |
| fs_kbeol0.6 | pact | uniform | lvt | 300.00 | area_L50_p20 | converged | 314.34 | 0.468 | 20.91 | 20.91 | thermal_runaway | - | - |
| fs_kbeol0.6 | pact | uniform | lvt | 358.15 | area_L50_p20 | converged | 379.30 | 0.855 | 1.52 | 1.52 | thermal_runaway | - | - |
| fs_kbeol0.6 | pact | uniform | ulvt | 300.00 | area_L50_p20 | converged | 316.11 | 0.529 | 4.773 | 4.773 | thermal_runaway | - | - |
| fs_kbeol0.6 | pact | uniform | ulvt | 358.15 | area_L50_p20 | thermal_runaway | - | - | 0.4633 | 0.4633 | thermal_runaway | - | - |
| fs_kbeol0.6 | pact | hotspot | svt | 300.00 | ring_L50_hotspot | converged | 316.50 | 1.230 | 223.5 | 223.5 | thermal_runaway | - | - |
| fs_kbeol0.6 | pact | hotspot | svt | 358.15 | ring_L50_hotspot | converged | 375.23 | 1.558 | 12.09 | 12.09 | thermal_runaway | - | - |
| fs_kbeol0.6 | pact | hotspot | lvt | 300.00 | ring_L50_hotspot | converged | 316.88 | 1.265 | 20.9 | 20.9 | thermal_runaway | - | - |
| fs_kbeol0.6 | pact | hotspot | lvt | 358.15 | ring_L50_hotspot | converged | 381.87 | 2.311 | 1.519 | 1.519 | thermal_runaway | - | - |
| fs_kbeol0.6 | pact | hotspot | ulvt | 300.00 | ring_L50_hotspot | converged | 318.66 | 1.431 | 4.772 | 4.772 | thermal_runaway | - | - |
| fs_kbeol0.6 | pact | hotspot | ulvt | 358.15 | ring_L50_hotspot | thermal_runaway | - | - | 0.4632 | 0.4632 | thermal_runaway | - | - |
| fs_kbeol0.6 | ice | uniform | svt | 300.00 | area_L50_p20 | converged | 313.96 | 0.455 | 223.7 | 223.7 | thermal_runaway | - | - |
| fs_kbeol0.6 | ice | uniform | svt | 358.15 | area_L50_p20 | converged | 372.69 | 0.576 | 12.1 | 12.1 | thermal_runaway | - | - |
| fs_kbeol0.6 | ice | uniform | lvt | 300.00 | area_L50_p20 | converged | 314.34 | 0.468 | 20.92 | 20.92 | thermal_runaway | - | - |
| fs_kbeol0.6 | ice | uniform | lvt | 358.15 | area_L50_p20 | converged | 379.30 | 0.855 | 1.52 | 1.52 | thermal_runaway | - | - |
| fs_kbeol0.6 | ice | uniform | ulvt | 300.00 | area_L50_p20 | converged | 316.11 | 0.529 | 4.775 | 4.775 | thermal_runaway | - | - |
| fs_kbeol0.6 | ice | uniform | ulvt | 358.15 | area_L50_p20 | thermal_runaway | - | - | 0.4635 | 0.4635 | thermal_runaway | - | - |
| fs_kbeol0.6 | ice | hotspot | svt | 300.00 | ring_L50_hotspot | converged | 316.58 | 1.230 | 223.6 | 223.6 | thermal_runaway | - | - |
| fs_kbeol0.6 | ice | hotspot | svt | 358.15 | ring_L50_hotspot | converged | 375.31 | 1.558 | 12.1 | 12.1 | thermal_runaway | - | - |
| fs_kbeol0.6 | ice | hotspot | lvt | 300.00 | ring_L50_hotspot | converged | 316.96 | 1.265 | 20.91 | 20.91 | thermal_runaway | - | - |
| fs_kbeol0.6 | ice | hotspot | lvt | 358.15 | ring_L50_hotspot | converged | 381.95 | 2.311 | 1.52 | 1.52 | thermal_runaway | - | - |
| fs_kbeol0.6 | ice | hotspot | ulvt | 300.00 | ring_L50_hotspot | converged | 318.74 | 1.431 | 4.774 | 4.774 | thermal_runaway | - | - |
| fs_kbeol0.6 | ice | hotspot | ulvt | 358.15 | ring_L50_hotspot | thermal_runaway | - | - | 0.4634 | 0.4634 | thermal_runaway | - | - |
| bs_kbeol0.6_tc50_kbs71 | pact | uniform | svt | 300.00 | area_L50_p20 | converged | 318.51 | 0.463 | 134.7 | 134.7 | thermal_runaway | 1.017 | 0.602 |
| bs_kbeol0.6_tc50_kbs71 | pact | uniform | svt | 358.15 | area_L50_p20 | converged | 377.64 | 0.592 | 7.246 | 7.246 | thermal_runaway | 1.027 | 0.599 |
| bs_kbeol0.6_tc50_kbs71 | pact | uniform | lvt | 300.00 | area_L50_p20 | converged | 319.13 | 0.480 | 13.01 | 13.01 | thermal_runaway | 1.025 | 0.622 |
| bs_kbeol0.6_tc50_kbs71 | pact | uniform | lvt | 358.15 | area_L50_p20 | thermal_runaway | - | - | 0.9278 | 0.9278 | thermal_runaway | - | 0.611 |
| bs_kbeol0.6_tc50_kbs71 | pact | uniform | ulvt | 300.00 | area_L50_p20 | converged | 322.12 | 0.560 | 3.039 | 3.039 | thermal_runaway | 1.059 | 0.637 |
| bs_kbeol0.6_tc50_kbs71 | pact | uniform | ulvt | 358.15 | area_L50_p20 | thermal_runaway | - | - | 0.2894 | 0.2894 | thermal_runaway | - | 0.625 |
| bs_kbeol0.6_tc50_kbs71 | pact | hotspot | svt | 300.00 | ring_L50_hotspot | converged | 339.68 | 1.252 | 128.8 | 128.8 | thermal_runaway | 1.017 | 0.576 |
| bs_kbeol0.6_tc50_kbs71 | pact | hotspot | svt | 358.15 | ring_L50_hotspot | converged | 399.14 | 1.601 | 6.878 | 6.878 | thermal_runaway | 1.028 | 0.569 |
| bs_kbeol0.6_tc50_kbs71 | pact | hotspot | lvt | 300.00 | ring_L50_hotspot | converged | 340.46 | 1.297 | 12.6 | 12.6 | thermal_runaway | 1.025 | 0.603 |
| bs_kbeol0.6_tc50_kbs71 | pact | hotspot | lvt | 358.15 | ring_L50_hotspot | thermal_runaway | - | - | 0.8939 | 0.8939 | thermal_runaway | - | 0.588 |
| bs_kbeol0.6_tc50_kbs71 | pact | hotspot | ulvt | 300.00 | ring_L50_hotspot | converged | 344.07 | 1.518 | 2.973 | 2.973 | thermal_runaway | 1.061 | 0.623 |
| bs_kbeol0.6_tc50_kbs71 | pact | hotspot | ulvt | 358.15 | ring_L50_hotspot | thermal_runaway | - | - | 0.2822 | 0.2822 | thermal_runaway | - | 0.609 |
| bs_kbeol0.6_tc50_kbs71 | ice | uniform | svt | 300.00 | area_L50_p20 | converged | 318.51 | 0.463 | 134.7 | 134.7 | thermal_runaway | 1.017 | 0.602 |
| bs_kbeol0.6_tc50_kbs71 | ice | uniform | svt | 358.15 | area_L50_p20 | converged | 377.64 | 0.592 | 7.246 | 7.246 | thermal_runaway | 1.027 | 0.599 |
| bs_kbeol0.6_tc50_kbs71 | ice | uniform | lvt | 300.00 | area_L50_p20 | converged | 319.13 | 0.480 | 13.01 | 13.01 | thermal_runaway | 1.025 | 0.622 |
| bs_kbeol0.6_tc50_kbs71 | ice | uniform | lvt | 358.15 | area_L50_p20 | thermal_runaway | - | - | 0.9278 | 0.9278 | thermal_runaway | - | 0.610 |
| bs_kbeol0.6_tc50_kbs71 | ice | uniform | ulvt | 300.00 | area_L50_p20 | converged | 322.12 | 0.560 | 3.039 | 3.039 | thermal_runaway | 1.059 | 0.636 |
| bs_kbeol0.6_tc50_kbs71 | ice | uniform | ulvt | 358.15 | area_L50_p20 | thermal_runaway | - | - | 0.2894 | 0.2894 | thermal_runaway | - | 0.624 |
| bs_kbeol0.6_tc50_kbs71 | ice | hotspot | svt | 300.00 | ring_L50_hotspot | converged | 339.78 | 1.252 | 128.6 | 128.6 | thermal_runaway | 1.017 | 0.575 |
| bs_kbeol0.6_tc50_kbs71 | ice | hotspot | svt | 358.15 | ring_L50_hotspot | converged | 399.25 | 1.602 | 6.868 | 6.868 | thermal_runaway | 1.028 | 0.568 |
| bs_kbeol0.6_tc50_kbs71 | ice | hotspot | lvt | 300.00 | ring_L50_hotspot | converged | 340.56 | 1.297 | 12.59 | 12.59 | thermal_runaway | 1.025 | 0.602 |
| bs_kbeol0.6_tc50_kbs71 | ice | hotspot | lvt | 358.15 | ring_L50_hotspot | thermal_runaway | - | - | 0.893 | 0.893 | thermal_runaway | - | 0.588 |
| bs_kbeol0.6_tc50_kbs71 | ice | hotspot | ulvt | 300.00 | ring_L50_hotspot | converged | 344.18 | 1.518 | 2.972 | 2.972 | thermal_runaway | 1.061 | 0.622 |
| bs_kbeol0.6_tc50_kbs71 | ice | hotspot | ulvt | 358.15 | ring_L50_hotspot | thermal_runaway | - | - | 0.2821 | 0.2821 | thermal_runaway | - | 0.609 |
| bs_kbeol0.6_tc50_kbs10 | pact | uniform | svt | 300.00 | area_L50_p20 | converged | 318.51 | 0.463 | 134.7 | 134.7 | thermal_runaway | 1.017 | 0.602 |
| bs_kbeol0.6_tc50_kbs10 | pact | uniform | svt | 358.15 | area_L50_p20 | converged | 377.64 | 0.592 | 7.246 | 7.246 | thermal_runaway | 1.027 | 0.599 |
| bs_kbeol0.6_tc50_kbs10 | pact | uniform | lvt | 300.00 | area_L50_p20 | converged | 319.13 | 0.480 | 13.01 | 13.01 | thermal_runaway | 1.025 | 0.622 |
| bs_kbeol0.6_tc50_kbs10 | pact | uniform | lvt | 358.15 | area_L50_p20 | thermal_runaway | - | - | 0.9278 | 0.9278 | thermal_runaway | - | 0.611 |
| bs_kbeol0.6_tc50_kbs10 | pact | uniform | ulvt | 300.00 | area_L50_p20 | converged | 322.12 | 0.560 | 3.039 | 3.039 | thermal_runaway | 1.059 | 0.637 |
| bs_kbeol0.6_tc50_kbs10 | pact | uniform | ulvt | 358.15 | area_L50_p20 | thermal_runaway | - | - | 0.2894 | 0.2894 | thermal_runaway | - | 0.625 |
| bs_kbeol0.6_tc50_kbs10 | pact | hotspot | svt | 300.00 | ring_L50_hotspot | converged | 346.18 | 1.252 | 108.5 | 108.5 | thermal_runaway | 1.017 | 0.486 |
| bs_kbeol0.6_tc50_kbs10 | pact | hotspot | svt | 358.15 | ring_L50_hotspot | converged | 405.98 | 1.603 | 5.703 | 5.703 | thermal_runaway | 1.029 | 0.472 |
| bs_kbeol0.6_tc50_kbs10 | pact | hotspot | lvt | 300.00 | ring_L50_hotspot | converged | 347.09 | 1.298 | 11.15 | 11.15 | thermal_runaway | 1.026 | 0.533 |
| bs_kbeol0.6_tc50_kbs10 | pact | hotspot | lvt | 358.15 | ring_L50_hotspot | thermal_runaway | - | - | 0.777 | 0.777 | thermal_runaway | - | 0.511 |
| bs_kbeol0.6_tc50_kbs10 | pact | hotspot | ulvt | 300.00 | ring_L50_hotspot | converged | 351.28 | 1.520 | 2.746 | 2.746 | thermal_runaway | 1.062 | 0.575 |
| bs_kbeol0.6_tc50_kbs10 | pact | hotspot | ulvt | 358.15 | ring_L50_hotspot | thermal_runaway | - | - | 0.258 | 0.258 | thermal_runaway | - | 0.557 |
| bs_kbeol0.6_tc50_kbs10 | ice | uniform | svt | 300.00 | area_L50_p20 | converged | 318.51 | 0.463 | 134.7 | 134.7 | thermal_runaway | 1.017 | 0.602 |
| bs_kbeol0.6_tc50_kbs10 | ice | uniform | svt | 358.15 | area_L50_p20 | converged | 377.64 | 0.592 | 7.246 | 7.246 | thermal_runaway | 1.027 | 0.599 |
| bs_kbeol0.6_tc50_kbs10 | ice | uniform | lvt | 300.00 | area_L50_p20 | converged | 319.13 | 0.480 | 13.01 | 13.01 | thermal_runaway | 1.025 | 0.622 |
| bs_kbeol0.6_tc50_kbs10 | ice | uniform | lvt | 358.15 | area_L50_p20 | thermal_runaway | - | - | 0.9278 | 0.9278 | thermal_runaway | - | 0.610 |
| bs_kbeol0.6_tc50_kbs10 | ice | uniform | ulvt | 300.00 | area_L50_p20 | converged | 322.12 | 0.560 | 3.039 | 3.039 | thermal_runaway | 1.059 | 0.636 |
| bs_kbeol0.6_tc50_kbs10 | ice | uniform | ulvt | 358.15 | area_L50_p20 | thermal_runaway | - | - | 0.2894 | 0.2894 | thermal_runaway | - | 0.624 |
| bs_kbeol0.6_tc50_kbs10 | ice | hotspot | svt | 300.00 | ring_L50_hotspot | converged | 346.35 | 1.252 | 107.7 | 107.7 | thermal_runaway | 1.017 | 0.482 |
| bs_kbeol0.6_tc50_kbs10 | ice | hotspot | svt | 358.15 | ring_L50_hotspot | converged | 406.16 | 1.603 | 5.66 | 5.66 | thermal_runaway | 1.029 | 0.468 |
| bs_kbeol0.6_tc50_kbs10 | ice | hotspot | lvt | 300.00 | ring_L50_hotspot | converged | 347.27 | 1.298 | 11.08 | 11.08 | thermal_runaway | 1.026 | 0.530 |
| bs_kbeol0.6_tc50_kbs10 | ice | hotspot | lvt | 358.15 | ring_L50_hotspot | thermal_runaway | - | - | 0.772 | 0.772 | thermal_runaway | - | 0.508 |
| bs_kbeol0.6_tc50_kbs10 | ice | hotspot | ulvt | 300.00 | ring_L50_hotspot | converged | 351.48 | 1.520 | 2.734 | 2.734 | thermal_runaway | 1.062 | 0.573 |
| bs_kbeol0.6_tc50_kbs10 | ice | hotspot | ulvt | 358.15 | ring_L50_hotspot | thermal_runaway | - | - | 0.2568 | 0.2568 | thermal_runaway | - | 0.554 |
| fs_kbeol1.2 | pact | uniform | svt | 300.00 | area_L50_p20 | converged | 313.96 | 0.455 | 223.6 | 223.6 | thermal_runaway | - | - |
| fs_kbeol1.2 | pact | uniform | svt | 358.15 | area_L50_p20 | converged | 372.69 | 0.576 | 12.1 | 12.1 | thermal_runaway | - | - |
| fs_kbeol1.2 | pact | uniform | lvt | 300.00 | area_L50_p20 | converged | 314.34 | 0.468 | 20.91 | 20.91 | thermal_runaway | - | - |
| fs_kbeol1.2 | pact | uniform | lvt | 358.15 | area_L50_p20 | converged | 379.30 | 0.855 | 1.52 | 1.52 | thermal_runaway | - | - |
| fs_kbeol1.2 | pact | uniform | ulvt | 300.00 | area_L50_p20 | converged | 316.11 | 0.529 | 4.773 | 4.773 | thermal_runaway | - | - |
| fs_kbeol1.2 | pact | uniform | ulvt | 358.15 | area_L50_p20 | thermal_runaway | - | - | 0.4633 | 0.4633 | thermal_runaway | - | - |
| fs_kbeol1.2 | pact | hotspot | svt | 300.00 | ring_L50_hotspot | converged | 316.50 | 1.230 | 223.5 | 223.5 | thermal_runaway | - | - |
| fs_kbeol1.2 | pact | hotspot | svt | 358.15 | ring_L50_hotspot | converged | 375.23 | 1.558 | 12.09 | 12.09 | thermal_runaway | - | - |
| fs_kbeol1.2 | pact | hotspot | lvt | 300.00 | ring_L50_hotspot | converged | 316.88 | 1.265 | 20.9 | 20.9 | thermal_runaway | - | - |
| fs_kbeol1.2 | pact | hotspot | lvt | 358.15 | ring_L50_hotspot | converged | 381.87 | 2.311 | 1.519 | 1.519 | thermal_runaway | - | - |
| fs_kbeol1.2 | pact | hotspot | ulvt | 300.00 | ring_L50_hotspot | converged | 318.66 | 1.431 | 4.772 | 4.772 | thermal_runaway | - | - |
| fs_kbeol1.2 | pact | hotspot | ulvt | 358.15 | ring_L50_hotspot | thermal_runaway | - | - | 0.4632 | 0.4632 | thermal_runaway | - | - |
| fs_kbeol1.2 | ice | uniform | svt | 300.00 | area_L50_p20 | converged | 313.96 | 0.455 | 223.7 | 223.7 | thermal_runaway | - | - |
| fs_kbeol1.2 | ice | uniform | svt | 358.15 | area_L50_p20 | converged | 372.69 | 0.576 | 12.1 | 12.1 | thermal_runaway | - | - |
| fs_kbeol1.2 | ice | uniform | lvt | 300.00 | area_L50_p20 | converged | 314.34 | 0.468 | 20.92 | 20.92 | thermal_runaway | - | - |
| fs_kbeol1.2 | ice | uniform | lvt | 358.15 | area_L50_p20 | converged | 379.30 | 0.855 | 1.52 | 1.52 | thermal_runaway | - | - |
| fs_kbeol1.2 | ice | uniform | ulvt | 300.00 | area_L50_p20 | converged | 316.11 | 0.529 | 4.775 | 4.775 | thermal_runaway | - | - |
| fs_kbeol1.2 | ice | uniform | ulvt | 358.15 | area_L50_p20 | thermal_runaway | - | - | 0.4635 | 0.4635 | thermal_runaway | - | - |
| fs_kbeol1.2 | ice | hotspot | svt | 300.00 | ring_L50_hotspot | converged | 316.58 | 1.230 | 223.6 | 223.6 | thermal_runaway | - | - |
| fs_kbeol1.2 | ice | hotspot | svt | 358.15 | ring_L50_hotspot | converged | 375.31 | 1.558 | 12.1 | 12.1 | thermal_runaway | - | - |
| fs_kbeol1.2 | ice | hotspot | lvt | 300.00 | ring_L50_hotspot | converged | 316.96 | 1.265 | 20.91 | 20.91 | thermal_runaway | - | - |
| fs_kbeol1.2 | ice | hotspot | lvt | 358.15 | ring_L50_hotspot | converged | 381.95 | 2.311 | 1.52 | 1.52 | thermal_runaway | - | - |
| fs_kbeol1.2 | ice | hotspot | ulvt | 300.00 | ring_L50_hotspot | converged | 318.74 | 1.431 | 4.774 | 4.774 | thermal_runaway | - | - |
| fs_kbeol1.2 | ice | hotspot | ulvt | 358.15 | ring_L50_hotspot | thermal_runaway | - | - | 0.4634 | 0.4634 | thermal_runaway | - | - |
| bs_kbeol1.2_tc50_kbs71 | pact | uniform | svt | 300.00 | area_L50_p20 | converged | 316.41 | 0.459 | 168.4 | 168.4 | thermal_runaway | 1.009 | 0.753 |
| bs_kbeol1.2_tc50_kbs71 | pact | uniform | svt | 358.15 | area_L50_p20 | converged | 375.34 | 0.584 | 9.087 | 9.087 | thermal_runaway | 1.014 | 0.751 |
| bs_kbeol1.2_tc50_kbs71 | pact | uniform | lvt | 300.00 | area_L50_p20 | converged | 316.92 | 0.474 | 16.03 | 16.03 | thermal_runaway | 1.013 | 0.767 |
| bs_kbeol1.2_tc50_kbs71 | pact | uniform | lvt | 358.15 | area_L50_p20 | converged | 386.31 | 0.989 | 1.153 | 1.153 | thermal_runaway | 1.156 | 0.759 |
| bs_kbeol1.2_tc50_kbs71 | pact | uniform | ulvt | 300.00 | area_L50_p20 | converged | 319.29 | 0.545 | 3.705 | 3.705 | thermal_runaway | 1.031 | 0.776 |
| bs_kbeol1.2_tc50_kbs71 | pact | uniform | ulvt | 358.15 | area_L50_p20 | thermal_runaway | - | - | 0.3559 | 0.3559 | thermal_runaway | - | 0.768 |
| bs_kbeol1.2_tc50_kbs71 | pact | hotspot | svt | 300.00 | ring_L50_hotspot | converged | 331.08 | 1.242 | 166.8 | 166.8 | thermal_runaway | 1.009 | 0.746 |
| bs_kbeol1.2_tc50_kbs71 | pact | hotspot | svt | 358.15 | ring_L50_hotspot | converged | 390.11 | 1.580 | 8.987 | 8.987 | thermal_runaway | 1.014 | 0.743 |
| bs_kbeol1.2_tc50_kbs71 | pact | hotspot | lvt | 300.00 | ring_L50_hotspot | converged | 331.63 | 1.282 | 15.92 | 15.92 | thermal_runaway | 1.013 | 0.762 |
| bs_kbeol1.2_tc50_kbs71 | pact | hotspot | lvt | 358.15 | ring_L50_hotspot | converged | 402.81 | 2.690 | 1.143 | 1.143 | thermal_runaway | 1.164 | 0.752 |
| bs_kbeol1.2_tc50_kbs71 | pact | hotspot | ulvt | 300.00 | ring_L50_hotspot | converged | 334.23 | 1.476 | 3.685 | 3.685 | thermal_runaway | 1.031 | 0.772 |
| bs_kbeol1.2_tc50_kbs71 | pact | hotspot | ulvt | 358.15 | ring_L50_hotspot | thermal_runaway | - | - | 0.3536 | 0.3536 | thermal_runaway | - | 0.763 |
| bs_kbeol1.2_tc50_kbs71 | ice | uniform | svt | 300.00 | area_L50_p20 | converged | 316.41 | 0.459 | 168.4 | 168.4 | thermal_runaway | 1.009 | 0.753 |
| bs_kbeol1.2_tc50_kbs71 | ice | uniform | svt | 358.15 | area_L50_p20 | converged | 375.34 | 0.584 | 9.087 | 9.087 | thermal_runaway | 1.014 | 0.751 |
| bs_kbeol1.2_tc50_kbs71 | ice | uniform | lvt | 300.00 | area_L50_p20 | converged | 316.91 | 0.474 | 16.03 | 16.03 | thermal_runaway | 1.013 | 0.766 |
| bs_kbeol1.2_tc50_kbs71 | ice | uniform | lvt | 358.15 | area_L50_p20 | converged | 386.31 | 0.989 | 1.153 | 1.153 | thermal_runaway | 1.157 | 0.759 |
| bs_kbeol1.2_tc50_kbs71 | ice | uniform | ulvt | 300.00 | area_L50_p20 | converged | 319.29 | 0.545 | 3.705 | 3.705 | thermal_runaway | 1.031 | 0.776 |
| bs_kbeol1.2_tc50_kbs71 | ice | uniform | ulvt | 358.15 | area_L50_p20 | thermal_runaway | - | - | 0.3559 | 0.3559 | thermal_runaway | - | 0.768 |
| bs_kbeol1.2_tc50_kbs71 | ice | hotspot | svt | 300.00 | ring_L50_hotspot | converged | 331.20 | 1.242 | 166.8 | 166.8 | thermal_runaway | 1.009 | 0.746 |
| bs_kbeol1.2_tc50_kbs71 | ice | hotspot | svt | 358.15 | ring_L50_hotspot | converged | 390.24 | 1.580 | 8.985 | 8.985 | thermal_runaway | 1.014 | 0.743 |
| bs_kbeol1.2_tc50_kbs71 | ice | hotspot | lvt | 300.00 | ring_L50_hotspot | converged | 331.76 | 1.282 | 15.92 | 15.92 | thermal_runaway | 1.013 | 0.761 |
| bs_kbeol1.2_tc50_kbs71 | ice | hotspot | lvt | 358.15 | ring_L50_hotspot | converged | 402.98 | 2.690 | 1.143 | 1.143 | thermal_runaway | 1.164 | 0.752 |
| bs_kbeol1.2_tc50_kbs71 | ice | hotspot | ulvt | 300.00 | ring_L50_hotspot | converged | 334.36 | 1.476 | 3.685 | 3.685 | thermal_runaway | 1.031 | 0.772 |
| bs_kbeol1.2_tc50_kbs71 | ice | hotspot | ulvt | 358.15 | ring_L50_hotspot | thermal_runaway | - | - | 0.3535 | 0.3535 | thermal_runaway | - | 0.763 |
| bs_kbeol1.2_tc50_kbs10 | pact | uniform | svt | 300.00 | area_L50_p20 | converged | 316.41 | 0.459 | 168.4 | 168.4 | thermal_runaway | 1.009 | 0.753 |
| bs_kbeol1.2_tc50_kbs10 | pact | uniform | svt | 358.15 | area_L50_p20 | converged | 375.34 | 0.584 | 9.087 | 9.087 | thermal_runaway | 1.014 | 0.751 |
| bs_kbeol1.2_tc50_kbs10 | pact | uniform | lvt | 300.00 | area_L50_p20 | converged | 316.92 | 0.474 | 16.03 | 16.03 | thermal_runaway | 1.013 | 0.767 |
| bs_kbeol1.2_tc50_kbs10 | pact | uniform | lvt | 358.15 | area_L50_p20 | converged | 386.31 | 0.989 | 1.153 | 1.153 | thermal_runaway | 1.156 | 0.759 |
| bs_kbeol1.2_tc50_kbs10 | pact | uniform | ulvt | 300.00 | area_L50_p20 | converged | 319.29 | 0.545 | 3.705 | 3.705 | thermal_runaway | 1.031 | 0.776 |
| bs_kbeol1.2_tc50_kbs10 | pact | uniform | ulvt | 358.15 | area_L50_p20 | thermal_runaway | - | - | 0.3559 | 0.3559 | thermal_runaway | - | 0.768 |
| bs_kbeol1.2_tc50_kbs10 | pact | hotspot | svt | 300.00 | ring_L50_hotspot | converged | 334.11 | 1.242 | 165.5 | 165.5 | thermal_runaway | 1.009 | 0.741 |
| bs_kbeol1.2_tc50_kbs10 | pact | hotspot | svt | 358.15 | ring_L50_hotspot | converged | 393.20 | 1.580 | 8.904 | 8.904 | thermal_runaway | 1.015 | 0.736 |
| bs_kbeol1.2_tc50_kbs10 | pact | hotspot | lvt | 300.00 | ring_L50_hotspot | converged | 334.69 | 1.282 | 15.83 | 15.83 | thermal_runaway | 1.013 | 0.757 |
| bs_kbeol1.2_tc50_kbs10 | pact | hotspot | lvt | 358.15 | ring_L50_hotspot | converged | 406.98 | 2.701 | 1.135 | 1.135 | thermal_runaway | 1.169 | 0.747 |
| bs_kbeol1.2_tc50_kbs10 | pact | hotspot | ulvt | 300.00 | ring_L50_hotspot | converged | 337.40 | 1.476 | 3.67 | 3.67 | thermal_runaway | 1.032 | 0.769 |
| bs_kbeol1.2_tc50_kbs10 | pact | hotspot | ulvt | 358.15 | ring_L50_hotspot | thermal_runaway | - | - | 0.352 | 0.352 | thermal_runaway | - | 0.760 |
| bs_kbeol1.2_tc50_kbs10 | ice | uniform | svt | 300.00 | area_L50_p20 | converged | 316.41 | 0.459 | 168.4 | 168.4 | thermal_runaway | 1.009 | 0.753 |
| bs_kbeol1.2_tc50_kbs10 | ice | uniform | svt | 358.15 | area_L50_p20 | converged | 375.34 | 0.584 | 9.087 | 9.087 | thermal_runaway | 1.014 | 0.751 |
| bs_kbeol1.2_tc50_kbs10 | ice | uniform | lvt | 300.00 | area_L50_p20 | converged | 316.91 | 0.474 | 16.03 | 16.03 | thermal_runaway | 1.013 | 0.766 |
| bs_kbeol1.2_tc50_kbs10 | ice | uniform | lvt | 358.15 | area_L50_p20 | converged | 386.31 | 0.989 | 1.153 | 1.153 | thermal_runaway | 1.157 | 0.759 |
| bs_kbeol1.2_tc50_kbs10 | ice | uniform | ulvt | 300.00 | area_L50_p20 | converged | 319.29 | 0.545 | 3.705 | 3.705 | thermal_runaway | 1.031 | 0.776 |
| bs_kbeol1.2_tc50_kbs10 | ice | uniform | ulvt | 358.15 | area_L50_p20 | thermal_runaway | - | - | 0.3559 | 0.3559 | thermal_runaway | - | 0.768 |
| bs_kbeol1.2_tc50_kbs10 | ice | hotspot | svt | 300.00 | ring_L50_hotspot | converged | 334.29 | 1.242 | 165.4 | 165.4 | thermal_runaway | 1.009 | 0.740 |
| bs_kbeol1.2_tc50_kbs10 | ice | hotspot | svt | 358.15 | ring_L50_hotspot | converged | 393.39 | 1.580 | 8.896 | 8.896 | thermal_runaway | 1.015 | 0.735 |
| bs_kbeol1.2_tc50_kbs10 | ice | hotspot | lvt | 300.00 | ring_L50_hotspot | converged | 334.88 | 1.282 | 15.82 | 15.82 | thermal_runaway | 1.013 | 0.756 |
| bs_kbeol1.2_tc50_kbs10 | ice | hotspot | lvt | 358.15 | ring_L50_hotspot | converged | 407.25 | 2.702 | 1.135 | 1.135 | thermal_runaway | 1.169 | 0.747 |
| bs_kbeol1.2_tc50_kbs10 | ice | hotspot | ulvt | 300.00 | ring_L50_hotspot | converged | 337.60 | 1.476 | 3.669 | 3.669 | thermal_runaway | 1.032 | 0.768 |
| bs_kbeol1.2_tc50_kbs10 | ice | hotspot | ulvt | 358.15 | ring_L50_hotspot | thermal_runaway | - | - | 0.3518 | 0.3518 | thermal_runaway | - | 0.759 |
| fs_kbeol3.0 | pact | uniform | svt | 300.00 | area_L50_p20 | converged | 313.96 | 0.455 | 223.6 | 223.6 | thermal_runaway | - | - |
| fs_kbeol3.0 | pact | uniform | svt | 358.15 | area_L50_p20 | converged | 372.69 | 0.576 | 12.1 | 12.1 | thermal_runaway | - | - |
| fs_kbeol3.0 | pact | uniform | lvt | 300.00 | area_L50_p20 | converged | 314.34 | 0.468 | 20.91 | 20.91 | thermal_runaway | - | - |
| fs_kbeol3.0 | pact | uniform | lvt | 358.15 | area_L50_p20 | converged | 379.30 | 0.855 | 1.52 | 1.52 | thermal_runaway | - | - |
| fs_kbeol3.0 | pact | uniform | ulvt | 300.00 | area_L50_p20 | converged | 316.11 | 0.529 | 4.773 | 4.773 | thermal_runaway | - | - |
| fs_kbeol3.0 | pact | uniform | ulvt | 358.15 | area_L50_p20 | thermal_runaway | - | - | 0.4633 | 0.4633 | thermal_runaway | - | - |
| fs_kbeol3.0 | pact | hotspot | svt | 300.00 | ring_L50_hotspot | converged | 316.50 | 1.230 | 223.5 | 223.5 | thermal_runaway | - | - |
| fs_kbeol3.0 | pact | hotspot | svt | 358.15 | ring_L50_hotspot | converged | 375.23 | 1.558 | 12.09 | 12.09 | thermal_runaway | - | - |
| fs_kbeol3.0 | pact | hotspot | lvt | 300.00 | ring_L50_hotspot | converged | 316.88 | 1.265 | 20.9 | 20.9 | thermal_runaway | - | - |
| fs_kbeol3.0 | pact | hotspot | lvt | 358.15 | ring_L50_hotspot | converged | 381.87 | 2.311 | 1.519 | 1.519 | thermal_runaway | - | - |
| fs_kbeol3.0 | pact | hotspot | ulvt | 300.00 | ring_L50_hotspot | converged | 318.66 | 1.431 | 4.772 | 4.772 | thermal_runaway | - | - |
| fs_kbeol3.0 | pact | hotspot | ulvt | 358.15 | ring_L50_hotspot | thermal_runaway | - | - | 0.4632 | 0.4632 | thermal_runaway | - | - |
| fs_kbeol3.0 | ice | uniform | svt | 300.00 | area_L50_p20 | converged | 313.96 | 0.455 | 223.7 | 223.7 | thermal_runaway | - | - |
| fs_kbeol3.0 | ice | uniform | svt | 358.15 | area_L50_p20 | converged | 372.69 | 0.576 | 12.1 | 12.1 | thermal_runaway | - | - |
| fs_kbeol3.0 | ice | uniform | lvt | 300.00 | area_L50_p20 | converged | 314.34 | 0.468 | 20.92 | 20.92 | thermal_runaway | - | - |
| fs_kbeol3.0 | ice | uniform | lvt | 358.15 | area_L50_p20 | converged | 379.30 | 0.855 | 1.52 | 1.52 | thermal_runaway | - | - |
| fs_kbeol3.0 | ice | uniform | ulvt | 300.00 | area_L50_p20 | converged | 316.11 | 0.529 | 4.775 | 4.775 | thermal_runaway | - | - |
| fs_kbeol3.0 | ice | uniform | ulvt | 358.15 | area_L50_p20 | thermal_runaway | - | - | 0.4635 | 0.4635 | thermal_runaway | - | - |
| fs_kbeol3.0 | ice | hotspot | svt | 300.00 | ring_L50_hotspot | converged | 316.58 | 1.230 | 223.6 | 223.6 | thermal_runaway | - | - |
| fs_kbeol3.0 | ice | hotspot | svt | 358.15 | ring_L50_hotspot | converged | 375.31 | 1.558 | 12.1 | 12.1 | thermal_runaway | - | - |
| fs_kbeol3.0 | ice | hotspot | lvt | 300.00 | ring_L50_hotspot | converged | 316.96 | 1.265 | 20.91 | 20.91 | thermal_runaway | - | - |
| fs_kbeol3.0 | ice | hotspot | lvt | 358.15 | ring_L50_hotspot | converged | 381.95 | 2.311 | 1.52 | 1.52 | thermal_runaway | - | - |
| fs_kbeol3.0 | ice | hotspot | ulvt | 300.00 | ring_L50_hotspot | converged | 318.74 | 1.431 | 4.774 | 4.774 | thermal_runaway | - | - |
| fs_kbeol3.0 | ice | hotspot | ulvt | 358.15 | ring_L50_hotspot | thermal_runaway | - | - | 0.4634 | 0.4634 | thermal_runaway | - | - |
| bs_kbeol3.0_tc50_kbs71 | pact | uniform | svt | 300.00 | area_L50_p20 | converged | 315.16 | 0.457 | 194 | 194 | thermal_runaway | 1.005 | 0.868 |
| bs_kbeol3.0_tc50_kbs71 | pact | uniform | svt | 358.15 | area_L50_p20 | converged | 373.98 | 0.580 | 10.49 | 10.49 | thermal_runaway | 1.007 | 0.867 |
| bs_kbeol3.0_tc50_kbs71 | pact | uniform | lvt | 300.00 | area_L50_p20 | converged | 315.59 | 0.471 | 18.31 | 18.31 | thermal_runaway | 1.006 | 0.876 |
| bs_kbeol3.0_tc50_kbs71 | pact | uniform | lvt | 358.15 | area_L50_p20 | converged | 382.29 | 0.907 | 1.324 | 1.324 | thermal_runaway | 1.061 | 0.871 |
| bs_kbeol3.0_tc50_kbs71 | pact | uniform | ulvt | 300.00 | area_L50_p20 | converged | 317.65 | 0.537 | 4.205 | 4.205 | thermal_runaway | 1.015 | 0.881 |
| bs_kbeol3.0_tc50_kbs71 | pact | uniform | ulvt | 358.15 | area_L50_p20 | thermal_runaway | - | - | 0.406 | 0.406 | thermal_runaway | - | 0.876 |
| bs_kbeol3.0_tc50_kbs71 | pact | hotspot | svt | 300.00 | ring_L50_hotspot | converged | 324.50 | 1.236 | 193.5 | 193.5 | thermal_runaway | 1.005 | 0.866 |
| bs_kbeol3.0_tc50_kbs71 | pact | hotspot | svt | 358.15 | ring_L50_hotspot | converged | 383.35 | 1.568 | 10.45 | 10.45 | thermal_runaway | 1.007 | 0.864 |
| bs_kbeol3.0_tc50_kbs71 | pact | hotspot | lvt | 300.00 | ring_L50_hotspot | converged | 324.95 | 1.273 | 18.27 | 18.27 | thermal_runaway | 1.006 | 0.874 |
| bs_kbeol3.0_tc50_kbs71 | pact | hotspot | lvt | 358.15 | ring_L50_hotspot | converged | 392.09 | 2.455 | 1.32 | 1.32 | thermal_runaway | 1.062 | 0.869 |
| bs_kbeol3.0_tc50_kbs71 | pact | hotspot | ulvt | 300.00 | ring_L50_hotspot | converged | 327.08 | 1.452 | 4.198 | 4.198 | thermal_runaway | 1.015 | 0.880 |
| bs_kbeol3.0_tc50_kbs71 | pact | hotspot | ulvt | 358.15 | ring_L50_hotspot | thermal_runaway | - | - | 0.4052 | 0.4052 | thermal_runaway | - | 0.875 |
| bs_kbeol3.0_tc50_kbs71 | ice | uniform | svt | 300.00 | area_L50_p20 | converged | 315.16 | 0.457 | 194 | 194 | thermal_runaway | 1.005 | 0.868 |
| bs_kbeol3.0_tc50_kbs71 | ice | uniform | svt | 358.15 | area_L50_p20 | converged | 373.98 | 0.580 | 10.49 | 10.49 | thermal_runaway | 1.007 | 0.866 |
| bs_kbeol3.0_tc50_kbs71 | ice | uniform | lvt | 300.00 | area_L50_p20 | converged | 315.59 | 0.471 | 18.31 | 18.31 | thermal_runaway | 1.006 | 0.875 |
| bs_kbeol3.0_tc50_kbs71 | ice | uniform | lvt | 358.15 | area_L50_p20 | converged | 382.29 | 0.907 | 1.324 | 1.324 | thermal_runaway | 1.061 | 0.871 |
| bs_kbeol3.0_tc50_kbs71 | ice | uniform | ulvt | 300.00 | area_L50_p20 | converged | 317.65 | 0.537 | 4.205 | 4.205 | thermal_runaway | 1.015 | 0.881 |
| bs_kbeol3.0_tc50_kbs71 | ice | uniform | ulvt | 358.15 | area_L50_p20 | thermal_runaway | - | - | 0.4061 | 0.4061 | thermal_runaway | - | 0.876 |
| bs_kbeol3.0_tc50_kbs71 | ice | hotspot | svt | 300.00 | ring_L50_hotspot | converged | 324.64 | 1.236 | 193.5 | 193.5 | thermal_runaway | 1.005 | 0.865 |
| bs_kbeol3.0_tc50_kbs71 | ice | hotspot | svt | 358.15 | ring_L50_hotspot | converged | 383.50 | 1.568 | 10.45 | 10.45 | thermal_runaway | 1.007 | 0.864 |
| bs_kbeol3.0_tc50_kbs71 | ice | hotspot | lvt | 300.00 | ring_L50_hotspot | converged | 325.10 | 1.273 | 18.27 | 18.27 | thermal_runaway | 1.006 | 0.874 |
| bs_kbeol3.0_tc50_kbs71 | ice | hotspot | lvt | 358.15 | ring_L50_hotspot | converged | 392.26 | 2.455 | 1.32 | 1.32 | thermal_runaway | 1.062 | 0.869 |
| bs_kbeol3.0_tc50_kbs71 | ice | hotspot | ulvt | 300.00 | ring_L50_hotspot | converged | 327.23 | 1.452 | 4.198 | 4.198 | thermal_runaway | 1.015 | 0.879 |
| bs_kbeol3.0_tc50_kbs71 | ice | hotspot | ulvt | 358.15 | ring_L50_hotspot | thermal_runaway | - | - | 0.4052 | 0.4052 | thermal_runaway | - | 0.874 |

Note: `s_crit_from_nominal` is reached from a nominal-voltage start (`V_0 = V_nom`, G4c convention); a lower-`V` stable branch may exist beyond the nominal-voltage thermal fold.

## Cross-PDK frontside PDN reference (ASAP7 M1-M6, not MATRIX-A5)

| Stack | Solver | Workload | Vt | Amb (K) | PDN | Status | Peak T (K) | Worst IR sum (mV) | s_crit (th) | s_crit_from_nominal | Mode |
|---|---|---|---|---:|---|---|---:|---:|---:|---:|---|
| fs_kbeol1.2 | pact | uniform | svt | 300.00 | c4_fs_ref | converged | 313.96 | 1.628 | 223.6 | 223.6 | thermal_runaway |
| fs_kbeol1.2 | pact | uniform | svt | 358.15 | c4_fs_ref | converged | 372.69 | 2.062 | 12.1 | 12.1 | thermal_runaway |
| fs_kbeol1.2 | pact | uniform | lvt | 300.00 | c4_fs_ref | converged | 314.34 | 1.674 | 20.91 | 20.91 | thermal_runaway |
| fs_kbeol1.2 | pact | uniform | lvt | 358.15 | c4_fs_ref | converged | 379.31 | 3.060 | 1.52 | 1.52 | thermal_runaway |
| fs_kbeol1.2 | pact | uniform | ulvt | 300.00 | c4_fs_ref | converged | 316.11 | 1.894 | 4.773 | 4.773 | thermal_runaway |
| fs_kbeol1.2 | pact | uniform | ulvt | 358.15 | c4_fs_ref | thermal_runaway | - | - | 0.4633 | 0.4633 | thermal_runaway |
| fs_kbeol1.2 | ice | uniform | svt | 300.00 | c4_fs_ref | converged | 313.96 | 1.628 | 223.7 | 223.7 | thermal_runaway |
| fs_kbeol1.2 | ice | uniform | svt | 358.15 | c4_fs_ref | converged | 372.69 | 2.062 | 12.1 | 12.1 | thermal_runaway |
| fs_kbeol1.2 | ice | uniform | lvt | 300.00 | c4_fs_ref | converged | 314.34 | 1.674 | 20.92 | 20.92 | thermal_runaway |
| fs_kbeol1.2 | ice | uniform | lvt | 358.15 | c4_fs_ref | converged | 379.30 | 3.059 | 1.52 | 1.52 | thermal_runaway |
| fs_kbeol1.2 | ice | uniform | ulvt | 300.00 | c4_fs_ref | converged | 316.11 | 1.894 | 4.775 | 4.775 | thermal_runaway |
| fs_kbeol1.2 | ice | uniform | ulvt | 358.15 | c4_fs_ref | thermal_runaway | - | - | 0.4635 | 0.4635 | thermal_runaway |
