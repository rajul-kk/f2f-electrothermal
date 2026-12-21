* ASAP7 TT RVT off-state current against drain bias (VDD), nfin 3, gate and source at their rails
.include /k/tt_osdi.pm
.option gmin=1e-18
vdn dn 0 0.7
vdp dp 0 0
vsp sp 0 0.7
Nmn dn 0 0 0 nmos_rvt l=21n nfin=3
Nmp dp sp sp sp pmos_rvt l=21n nfin=3
.control
pre_osdi /opt/spice/osdi/bsimcmg.osdi
foreach t 25 100
  option temp = $t
  dc vdn 0.45 0.75 0.05
  print -i(vdn)
  dc vsp 0.45 0.75 0.05
  print i(vdp)
end
.endc
.end
