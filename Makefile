.PHONY: lint regress regress-single mutate cdc gls pnr clean
RTL = rtl/axis_ingress.sv rtl/axis_ingress_voq.sv rtl/qos_arbiter.sv rtl/axis_egress.sv rtl/axis_router.sv
CDC = $(wildcard rtl/cdc/*.sv)
SEEDS ?= 10
lint:    ; verilator --lint-only -Wall $(RTL) --top axis_router
	verilator --lint-only -Wall $(RTL) --top axis_router -GVOQ=0
	verilator --lint-only -Wall $(RTL) $(CDC) --top axis_router_cdc
regress: ; python3 scripts/regress.py --seeds $(SEEDS)
regress-single: ; python3 scripts/regress.py --arch single --seeds $(SEEDS)
mutate:  ; python3 scripts/mutate.py
cdc:     ; python3 scripts/cdc.py --seeds $(SEEDS)
gls:     ; python3 scripts/gls.py
pnr:     ; python3 pnr/run.py
clean:   ; rm -rf build_voq build_single build_mut build_pnr build_gls build_cdc
