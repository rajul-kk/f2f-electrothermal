V0 solid-only 1D silicon slab (L=1 mm, k=150 W/m/K, q=1e5 W/m^2, h=1e3 W/m^2/K, T_amb=300 K) using chtMultiRegionSimpleFoam (one solid region `slab`; exercises the same heSolidThermo + externalWallHeatFluxTemperature stack as G6's CHT chip case).
Coarse run (1x1x50): `blockMesh -region slab && chtMultiRegionSimpleFoam && postProcess -region slab -latestTime`
Fine run (1x1x200, in a copy of this case): `blockMesh -region slab -dict system/slab/blockMeshDict.fine && chtMultiRegionSimpleFoam && postProcess -region slab -latestTime`
Check: `python3 gates/g6/v0_exact.py <coarse_case> --fine <fine_case>` (exact T(0) = 400.666667 K, T(L) = 400.0 K).
Pass: `|T_hot_num - T(0)| <= 1e-3 K` on both coarse and fine meshes, with fine error <= coarse error (or both <= 1e-4 K).
