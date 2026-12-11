"""Media inventory configuration.

Units: every quantity below ends up in SINGLE PLATES (or tubes) inside the simulation.

Two replenishment mechanisms, both optional per medium (modules/inventory.py):
  * STANDING order : `order_frequency` days -> `standing_order_qty` plates arrive on that cycle, whatever the stock.
  * SHORTAGE order : when (on hand + on order) <= `reorder_point` plates, order `order_qty` plates, delivered after
                     `lead_time_days` (default: MediaInventory's order_lead_time_days, set from params).
A medium with `reorder_point = None` has no shortage trigger (standing only); `order_frequency = None` means no standing order.
"""

# ---- what lab's table says -------------------------------------------------------------------
# minimum_order_qnty  = number of ordering units (cases/sleeves) per order      <- CONFIRM what "Minimum Reorder" means
# plates_per_order    = plates in one unit                                      <- CONFIRM (see note in the chat: 60 x 67 = 4,020)
# order_frequency     = days between standing deliveries, None if no standing order

# Blood, MacConkey, CNA, and GN broth all still starved
# real_world_media_orders = {
#     "Blood_Agar":     {"minimum_order_qnty": 60, "plates_per_order": 67, "order_frequency": 7},
#     "MacConkey":      {"minimum_order_qnty": 30, "plates_per_order": 30, "order_frequency": 7},
#     # "MacConkey":      {"minimum_order_qnty": 12, "plates_per_order": 15, "order_frequency": 7}, # 64% media starved
#     "CNA_Agar":       {"minimum_order_qnty": 17, "plates_per_order": 18, "order_frequency": 30},
#     # "CNA_Agar":         {"minimum_order_qnty": 22, "plates_per_order" = 18, "order_frequency" = 30}, # unclear to me in chad's table he wrote standing order 22 deliveryed once a month, but the column says 17
#     "Chocolate_Agar": {"minimum_order_qnty": 32, "plates_per_order": 35, "order_frequency": 30},
#     # "Chocolate_Agar":   {"minimum_order_qnty": 48, "plates_per_order" = 35, "order_frequency" = 30}, # unclear to me in chad's table he wrote standing order 48 deliveryed once 
#     "ThayerMartin":   {"minimum_order_qnty": 6,  "plates_per_order": 8,  "order_frequency": None},
#     "ChromeAgar":     {"minimum_order_qnty": 30,  "plates_per_order": 30,  "order_frequency": None},
#     # "ChromeAgar":     {"minimum_order_qnty": 7,  "plates_per_order": 8,  "order_frequency": None}, # 78 % would be starved
#     "GN_Broth":       {"minimum_order_qnty": 13, "plates_per_order": 15, "order_frequency": None},
#     "CT-SMAC":        {"minimum_order_qnty": 74, "plates_per_order": 80, "order_frequency": None},
#     "TCBS":           {"minimum_order_qnty": 4,  "plates_per_order": 7,  "order_frequency": None},
# }


# =================================
# =================================
# PRICING 
# =================================
# =================================

# ---- Where the numbers come from ------------------------------------------------------------
PRICE_SOURCES = {
    "medex":   {"company": "Medex Supply (Hardy Diagnostics G35)",
                "url": "https://medexsupply.com/macconkey-agar-petri-dish-15x100mm-10-pk"},
    "cenmed":  {"company": "Cenmed (Hardy Diagnostics G35 PK10)",
                "url": "https://cenmed.com/macconkey-agar-15x100mm-plate-c08-0439-636"},
    "fisher_ca": {"company": "Fisher Scientific Canada (Hardy Diagnostics A10)",
                  "url": "https://www.fishersci.ca/shop/products/blood-agar-plate/p-200005334"},
    "teknova": {"company": "Teknova B0142 (research/environmental grade, upper bound)",
                "url": "https://teknova.com/content/teknova/us/en/products/product-page.html/b0142.html"},
    "hardy":   {"company": "Hardy Diagnostics (catalog target; price not public)",
                "url": "https://www.hardydiagnostics.com"},
    "tiger":    {"company": "Tiger Medical (BD BACTEC plastic vials 442027, 50/pk; list $403.12, listed price $303.09)",
                "url": "https://tigermedical.com/products/bactec-medium-culture-bd442027-oo"},
    "none":    {"company": "No source found", "url": None},
}

ESTIMATE_ANCHOR_PER_PLATE = 23.71 / 10   # Blood agar: Hardy A10, $23.71 per 10


# ---- Raw inputs: pack_size + pack_price (None = no public price found) -----------------------
# _RAW_PRICING = {
#     # "Blood_Agar":     {"pack_size": 10, "pack_price": 23.71, "source": "fisher_ca", "note": "Hardy A10; page is .ca, currency not shown"}, # 23.71 canadian dollars ~16.58 USD (12/9/26) 
#     "Blood_Agar":     {"pack_size": 10, "pack_price": 16.58, "source": "fisher_ca", "note": "Hardy A10; page is .ca, currency not shown"}, # 23.71 canadian dollars ~16.58 USD (12/9/26) 
#     "MacConkey":      {"pack_size": 10, "pack_price": 15.95, "source": "medex",     "note": "Hardy G35; Cenmed lists 24.48"},
#     "Chocolate_Agar": {"pack_size": 10, "pack_price": None,  "source": "hardy",     "note": "Hardy E14, price hidden"},
#     "CNA_Agar":       {"pack_size": 10, "pack_price": None,  "source": "hardy",     "note": "Columbia CNA w/ 5% SB"},
#     "ChromeAgar":     {"pack_size": 10, "pack_price": None,  "source": "hardy",     "note": "HardyCHROM line"},
#     "GN_Broth":       {"pack_size": 10, "pack_price": None,  "source": "none",      "note": "tube/broth, no listing checked"},
#     "ThayerMartin":   {"pack_size": 10, "pack_price": None,  "source": "hardy",     "note": "Fisher 23-001-732, price hidden"},
#     "CT-SMAC":        {"pack_size": 10, "pack_price": None,  "source": "hardy",     "note": "price hidden"},
#     "HE_Agar":        {"pack_size": 10, "pack_price": None,  "source": "hardy",     "note": "price hidden"},
#     "Campy_CVA":      {"pack_size": 10, "pack_price": None,  "source": "none",      "note": "no listing checked"},
#     "BCSA_Agar":      {"pack_size": 10, "pack_price": None,  "source": "hardy",     "note": "price hidden"},
#     "TCBS":           {"pack_size": 10, "pack_price": None,  "source": "hardy",     "note": "Fisher 23-001-813 / Hardy G55, price hidden"},
#     "MTM":            {"pack_size": 10, "pack_price": None,  "source": "hardy",     "note": "same product family as ThayerMartin"},
#     "Aerobe_Blood_culture_bottles":  {"pack_size": 50, "pack_price": 303.09, "source": "tiger"},
#     "Anerobe_Blood_culture_bottles": {"pack_size": 50, "pack_price": 303.09, "source": "tiger"},  # same listing page; confirm anaerobic SKU price
# }

# real_world_media_orders = {
#     "Blood_Agar":     {"minimum_order_qnty": 80, "plates_per_order": 67, "order_frequency": 7},
#     "MacConkey":      {"minimum_order_qnty": 50, "plates_per_order": 30, "order_frequency": 7},
#     "CNA_Agar":       {"minimum_order_qnty": 50, "plates_per_order": 18, "order_frequency": 30},
#     "Chocolate_Agar": {"minimum_order_qnty": 32, "plates_per_order": 35, "order_frequency": 30},
#     "ThayerMartin":   {"minimum_order_qnty": 6,  "plates_per_order": 8,  "order_frequency": None},
#     "ChromeAgar":     {"minimum_order_qnty": 30,  "plates_per_order": 30,  "order_frequency": None},
#     "GN_Broth":       {"minimum_order_qnty": 20, "plates_per_order": 15, "order_frequency": None},
#     "CT-SMAC":        {"minimum_order_qnty": 74, "plates_per_order": 80, "order_frequency": None},
#     "TCBS":           {"minimum_order_qnty": 4,  "plates_per_order": 7,  "order_frequency": None},
# }


# ROP: Re-order point
# Shelf == shelf life
# Initial -- start of sim value
# Freq == order frequency
# Order Quantitiy == # of units * per unit

_MEDIA_SPECS = {
    "Blood_Agar":                    {"pack": 10, "pack_price": 16.58,  "source": "fisher_ca", "cost_mult": 1.0, "shelf": 90,  "rop": 400, "initial": 2200, "units": 140, "per_unit": 10, "freq": 7},
    "Chocolate_Agar":                {"pack": 10, "pack_price": None,   "source": "hardy",     "cost_mult": 1.2, "shelf": 60,  "rop": 200,  "initial": 1800,  "units": 130,  "per_unit": 10, "freq": 30},
    "MacConkey":                     {"pack": 10, "pack_price": 15.95,  "source": "medex",     "cost_mult": 1.0, "shelf": 60,  "rop": 120,  "initial": 600,  "units": 30,  "per_unit": 10, "freq": 7},
    "CNA_Agar":                      {"pack": 10, "pack_price": None,   "source": "hardy",     "cost_mult": 1.3, "shelf": 60,  "rop": 150,  "initial": 1200,  "units": 90,  "per_unit": 10, "freq": 30},
    "ChromeAgar":                    {"pack": 10, "pack_price": None,   "source": "hardy",     "cost_mult": 2.5, "shelf": 60,  "rop": 550,  "initial": 1500,  "units": 120,  "per_unit": 10, "freq": None},
    "GN_Broth":                      {"pack": 10, "pack_price": None,   "source": "none",      "cost_mult": 1.5, "shelf": 150, "rop": 50,  "initial": 250,  "units": 15,   "per_unit": 10, "freq": None},
    "ThayerMartin":                  {"pack": 10, "pack_price": None,   "source": "hardy",     "cost_mult": 2.0, "shelf": 60,  "rop": 10,   "initial": 40,   "units": 2,    "per_unit": 10, "freq": None},
    "CT-SMAC":                       {"pack": 10, "pack_price": None,   "source": "hardy",     "cost_mult": 2.2, "shelf": 30,  "rop": 30,  "initial": 150,  "units": 6,  "per_unit": 10, "freq": None},
    "HE_Agar":                       {"pack": 10, "pack_price": None,   "source": "hardy",     "cost_mult": 1.4, "shelf": 30,  "rop": 30,   "initial": 150,  "units": 10,  "per_unit": 10, "freq": None},
    "Campy_CVA":                     {"pack": 10, "pack_price": None,   "source": "none",      "cost_mult": 2.0, "shelf": 30,  "rop": 30,   "initial": 150,  "units": 10,  "per_unit": 10, "freq": None},
    "BCSA_Agar":                     {"pack": 10, "pack_price": None,   "source": "hardy",     "cost_mult": 2.5, "shelf": 30,  "rop": 10,   "initial": 40,   "units": 2,   "per_unit": 10, "freq": None},
    "TCBS":                          {"pack": 10, "pack_price": None,   "source": "hardy",     "cost_mult": 1.8, "shelf": 90,  "rop": 50,    "initial": 100,   "units": 4,    "per_unit": 10, "freq": None},
    "MTM":                           {"pack": 10, "pack_price": None,   "source": "hardy",     "cost_mult": 2.0, "shelf": 30,  "rop": 50,    "initial": 100,   "units": 5,    "per_unit": 10, "freq": None},
    
    "Aerobe_Blood_culture_bottles":  {"pack": 50, "pack_price": 303.09, "source": "tiger",     "cost_mult": 3.0, "shelf": 30,  "rop": 350,  "initial": 1000,  "units": 15,   "per_unit": 50, "freq": None},
    "Anerobe_Blood_culture_bottles": {"pack": 50, "pack_price": 303.09, "source": "tiger",     "cost_mult": 3.0, "shelf": 30,  "rop": 350,   "initial": 1000,  "units": 15,   "per_unit": 50, "freq": None},
}

# cost_mult: Used only where basis == "estimate" (your original relative multipliers vs. SBA = 1.0)


def _build_all_media() -> tuple[dict, dict]:
    pricing, config = {}, {}
    for media, s in _MEDIA_SPECS.items():
        pack_size, pack_price = s["pack"], s["pack_price"]
        if pack_price is not None:
            per_plate, basis = pack_price / pack_size, "catalog"
        else:
            per_plate, basis = ESTIMATE_ANCHOR_PER_PLATE * s["cost_mult"], "estimate"

        src = PRICE_SOURCES[s["source"]]
        pricing[media] = {
            "price_per_100": round(per_plate * 100, 2),
            "price_per_plate": round(per_plate, 4),
            "company": src["company"],
            "source_url": src["url"],
            "basis": basis,
        }

        order_qty = s["units"] * s["per_unit"]
        freq = s["freq"]
        config[media] = {
            "cost": float(round(per_plate, 4)),
            "shelf_life": s["shelf"],
            "reorder_point": s["rop"],
            "order_qty": order_qty,
            "initial": s["initial"],
            "order_frequency": freq,
            "standing_order_qty": order_qty if freq else None,
            "standing_order_interval_days": freq,
        }
    return pricing, config


MEDIA_PRICING, MEDIA_CONFIG = _build_all_media()