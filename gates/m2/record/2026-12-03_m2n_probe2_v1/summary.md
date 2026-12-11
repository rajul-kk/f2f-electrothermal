## Summary

| design | rc | wall_s | reached_route | drt_complete | stop_reason | machine_sampled_peak_MiB | die_um | cut | area_ratio | std_cells_up_bot | cross_tier_nets | pg_check | frontend_pdn_s | placement_s | placement_peak_MiB | cts_s | cts_peak_MiB | grt_s | grt_peak_MiB | drt_s | drt_peak_MiB | grt_usage_pct | grt_overflow_H_V_tot | grt_cong_warn_err | drt_0073 | drt_iters_done | drt_last_markers | drt_log_peak_MB | partial_logs |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tpu | 0 | 6392 | True | True | none | 22518 | (65.86, 65.86) | 521 | (0.470598, 0.529402) | (18956, 20914) | 292 | PASS | 456 | 802 | 996 | 202 | 761 | 1963 | 1520 | 2953 | 6171 | 14.06 | 0/0/0 | (0, 0) | 0 | 5 | 101 | 6170.92 | None |

## Stages

| stage | group | elapsed_s | peak_MiB | status |
|---|---|---|---|---|
| 1_1_yosys.log | frontend_pdn | 128.85 | 437 | complete |
| 2_1_floorplan.log | frontend_pdn | 9.05 | 384 | complete |
| 2_2_floorplan_io.log | frontend_pdn | 27.61 | 337 | complete |
| 2_tritonpart.log | frontend_pdn | 176.74 | 619 | complete |
| 2_3d_views.log | frontend_pdn | 15.43 | 673 | complete |
| 2_3_floorplan_3d.log | frontend_pdn | 7.55 | 393 | complete |
| 2_4_floorplan_io.log | frontend_pdn | 7.22 | 374 | complete |
| 2_4_floorplan_split.log | frontend_pdn | 15.85 | 479 | complete |
| 2_5_place_macro_upper.log | frontend_pdn | 10.29 | 513 | complete |
| 2_5_place_macro_bottom.log | frontend_pdn | 10.37 | 513 | complete |
| 2_6_floorplan_pdn_bottom.log | frontend_pdn | 20.32 | 582 | complete |
| 2_6_floorplan_pdn_upper.log | frontend_pdn | 26.54 | 699 | complete |
| 3_place_init.log | placement | 25.24 | 525 | complete |
| 3_place_init_upper.log | placement | 26.23 | 525 | complete |
| 3_place_init_bottom.log | placement | 24.87 | 527 | complete |
| 3_place_upper.log | placement | 133.68 | 986 | complete |
| 3_place_bottom.log | placement | 135.11 | 996 | complete |
| 3_3_gp2lg.log | placement | 0.2 | 89 | complete |
| 3_5_lg_upper.log | placement | 299.66 | 845 | complete |
| 3_4_lg_bottom.log | placement | 156.75 | 929 | complete |
| 4_0_cts.log | cts | 111.18 | 761 | complete |
| 4_1_cts_post.log | cts | 90.65 | 756 | complete |
| 5_1_grt.log | grt | 1963.27 | 1520 | complete |
| 5_2_route.log | drt | 2953.32 | 6171 | complete |

## DRT Iterations

| iter | kind | elapsed_s | violations | memory_MB | peak_MB | complete |
|---|---|---|---|---|---|---|
| 0 | optimization | 833 | 17634 | 5149.49 | 5584.69 | True |
| 1 | optimization | 730 | 1995 | 5438.09 | 5974.01 | True |
| 2 | optimization | 683 | 1582 | 5457.37 | 5993.51 | True |
| 3 | optimization | 445 | 264 | 5512.39 | 6170.92 | True |
| 4 | optimization | 188 | 101 | 5384.52 | 6170.92 | True |
