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
_RAW_PRICING = {
    # "Blood_Agar":     {"pack_size": 10, "pack_price": 23.71, "source": "fisher_ca", "note": "Hardy A10; page is .ca, currency not shown"}, # 23.71 canadian dollars ~16.58 USD (12/9/26) 
    "Blood_Agar":     {"pack_size": 10, "pack_price": 16.58, "source": "fisher_ca", "note": "Hardy A10; page is .ca, currency not shown"}, # 23.71 canadian dollars ~16.58 USD (12/9/26) 
    "MacConkey":      {"pack_size": 10, "pack_price": 15.95, "source": "medex",     "note": "Hardy G35; Cenmed lists 24.48"},
    "Chocolate_Agar": {"pack_size": 10, "pack_price": None,  "source": "hardy",     "note": "Hardy E14, price hidden"},
    "CNA_Agar":       {"pack_size": 10, "pack_price": None,  "source": "hardy",     "note": "Columbia CNA w/ 5% SB"},
    "ChromeAgar":     {"pack_size": 10, "pack_price": None,  "source": "hardy",     "note": "HardyCHROM line"},
    "GN_Broth":       {"pack_size": 10, "pack_price": None,  "source": "none",      "note": "tube/broth, no listing checked"},
    "ThayerMartin":   {"pack_size": 10, "pack_price": None,  "source": "hardy",     "note": "Fisher 23-001-732, price hidden"},
    "CT-SMAC":        {"pack_size": 10, "pack_price": None,  "source": "hardy",     "note": "price hidden"},
    "HE_Agar":        {"pack_size": 10, "pack_price": None,  "source": "hardy",     "note": "price hidden"},
    "Campy_CVA":      {"pack_size": 10, "pack_price": None,  "source": "none",      "note": "no listing checked"},
    "BCSA_Agar":      {"pack_size": 10, "pack_price": None,  "source": "hardy",     "note": "price hidden"},
    "TCBS":           {"pack_size": 10, "pack_price": None,  "source": "hardy",     "note": "Fisher 23-001-813 / Hardy G55, price hidden"},
    "MTM":            {"pack_size": 10, "pack_price": None,  "source": "hardy",     "note": "same product family as ThayerMartin"},
    "Aerobe_Blood_culture_bottles":  {"pack_size": 50, "pack_price": 303.09, "source": "tiger"},
    "Anerobe_Blood_culture_bottles": {"pack_size": 50, "pack_price": 303.09, "source": "tiger"},  # same listing page; confirm anaerobic SKU price
}

# Used only where basis == "estimate" (your original relative multipliers vs. SBA = 1.0)
FALLBACK_COST_MULTIPLIERS = {
    "Blood_Agar": 1.0, "Chocolate_Agar": 1.2, 
    "MacConkey": 1.0, "CNA_Agar": 1.3,
    "ChromeAgar": 2.5, "GN_Broth": 1.5,
    "ThayerMartin": 2.0, "CT-SMAC": 2.2,
    "HE_Agar": 1.4, "Campy_CVA": 2.0, 
    "BCSA_Agar": 2.5, "TCBS": 1.8, 
    "MTM": 2.0,
    "Aerobe_Blood_culture_bottles": 3.0, "Anerobe_Blood_culture_bottles": 3.0,
}


def _build_media_pricing() -> dict:
    table = {}
    for media, raw in _RAW_PRICING.items():
        if raw["pack_price"] is not None:
            per_plate, basis = raw["pack_price"] / raw["pack_size"], "catalog"
        else:
            per_plate, basis = ESTIMATE_ANCHOR_PER_PLATE * FALLBACK_COST_MULTIPLIERS[media], "estimate"
        src = PRICE_SOURCES[raw["source"]]
        table[media] = {
            "price_per_100":   round(per_plate * 100, 2),
            "price_per_plate": round(per_plate, 4),
            "company":         src["company"],
            "source_url":      src["url"],
            "basis":           basis,
        }
    return table


MEDIA_PRICING = _build_media_pricing()

def _cost(media: str) -> float:
    return MEDIA_PRICING[media]["price_per_plate"]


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


real_world_media_orders = {
    "Blood_Agar":     {"minimum_order_qnty": 920, "plates_per_order": 10, "order_frequency": 7},
    "MacConkey":      {"minimum_order_qnty": 165, "plates_per_order": 10, "order_frequency": 7},
    "CNA_Agar":       {"minimum_order_qnty": 160, "plates_per_order": 10, "order_frequency": 30},
    "Chocolate_Agar": {"minimum_order_qnty": 120, "plates_per_order": 10, "order_frequency": 30},
    "ThayerMartin":   {"minimum_order_qnty": 6,   "plates_per_order": 10, "order_frequency": None},
    "ChromeAgar":     {"minimum_order_qnty": 100, "plates_per_order": 10, "order_frequency": None},
    "GN_Broth":       {"minimum_order_qnty": 30, "plates_per_order": 10, "order_frequency": None},
    "CT-SMAC":        {"minimum_order_qnty": 600, "plates_per_order": 10, "order_frequency": None},
    "TCBS":           {"minimum_order_qnty": 4,  "plates_per_order": 10, "order_frequency": None},
}

# base_media_config = {
#     "Blood_Agar":      {"cost": 1.0, "shelf_life": 90, "reorder_point": 9600, "order_qty": 13500, "initial": 16400},
#     "Chocolate_Agar":  {"cost": 1.0, "shelf_life": 60, "reorder_point": 5400, "order_qty": 7500,  "initial": 9200},
#     "MacConkey":       {"cost": 1.0, "shelf_life": 60, "reorder_point": 5400, "order_qty": 7500,  "initial": 9200},
#     "CNA_Agar":        {"cost": 1.0, "shelf_life": 60, "reorder_point": 4000, "order_qty": 5600,  "initial": 6800},
#     "ChromeAgar":      {"cost": 2.0, "shelf_life": 60, "reorder_point": 3220, "order_qty": 56,  "initial": 5470},
#     "GN_Broth":        {"cost": 1.0, "shelf_life": 150, "reorder_point": 1500,  "order_qty": 1000,   "initial": 2500}, # fastidious organism broth
#     "ThayerMartin":    {"cost": 1.0, "shelf_life": 60, "reorder_point": 120,   "order_qty": 100,    "initial": 200},
#     "CT-SMAC":         {"cost": 1.0, "shelf_life": 30, "reorder_point": 1000, "order_qty": 1000,  "initial": 1200},
#     # "FastidiousBroth": {"cost": 1.0, "shelf_life": 150, "reorder_point": 420,  "order_qty": 195,  "initial": 710},

#     "HE_Agar":         {"cost": 1.0, "shelf_life": 30, "reorder_point": 9000, "order_qty": 1100,  "initial": 1500},
#     "Campy_CVA":       {"cost": 1.0, "shelf_life": 30, "reorder_point": 900, "order_qty": 1100,  "initial": 1500},
#     "BCSA_Agar":       {"cost": 1.0, "shelf_life": 30, "reorder_point": 100, "order_qty": 100,  "initial": 200},
#     "TCBS":            {"cost": 1.0, "shelf_life": 90, "reorder_point": 50, "order_qty": 50,  "initial": 100},
#     "MTM":             {"cost": 1.0, "shelf_life": 30, "reorder_point": 50,  "order_qty": 50,   "initial": 100},
#     # "IMA":             {"cost": 1.0, "shelf_life": 20, "reorder_point": 10,   "order_qty": 10,    "initial": 15},

#     "Aerobe_Blood_culture_bottles": {"cost": 1.0, "shelf_life": 30, "reorder_point": 1500, "order_qty": 3000, "initial": 5000,},
#     "Anerobe_Blood_culture_bottles": {"cost": 1.0, "shelf_life": 30, "reorder_point": 500, "order_qty": 3000, "initial": 2500,},

# }

base_media_config = {
    "Blood_Agar":      {"cost": _cost("Blood_Agar"),     "shelf_life": 90, "reorder_point": 9600, "order_qty": 13500, "initial": 16400},
    "Chocolate_Agar":  {"cost": _cost("Chocolate_Agar"), "shelf_life": 60, "reorder_point": 5400, "order_qty": 7500,  "initial": 9200},
    "MacConkey":       {"cost": _cost("MacConkey"),      "shelf_life": 60, "reorder_point": 5400, "order_qty": 7500,  "initial": 9200},
    "CNA_Agar":        {"cost": _cost("CNA_Agar"),       "shelf_life": 60, "reorder_point": 4000, "order_qty": 5600,  "initial": 6800},
    "ChromeAgar":      {"cost": _cost("ChromeAgar"),     "shelf_life": 60, "reorder_point": 3220, "order_qty": 900,  "initial": 5470},
    "GN_Broth":        {"cost": _cost("GN_Broth"),       "shelf_life": 150, "reorder_point": 1500,  "order_qty": 1000,   "initial": 2500}, # fastidious organism broth
    "ThayerMartin":    {"cost": _cost("ThayerMartin"),   "shelf_life": 60, "reorder_point": 120,   "order_qty": 100,    "initial": 200},
    "CT-SMAC":         {"cost": _cost("CT-SMAC"),        "shelf_life": 30, "reorder_point": 1000, "order_qty": 1000,  "initial": 1200},

    "HE_Agar":         {"cost": _cost("HE_Agar"),        "shelf_life": 30, "reorder_point": 900, "order_qty": 1100,  "initial": 1500},
    "Campy_CVA":       {"cost": _cost("Campy_CVA"),      "shelf_life": 30, "reorder_point": 900, "order_qty": 1100,  "initial": 1500},
    "BCSA_Agar":       {"cost": _cost("BCSA_Agar"),      "shelf_life": 30, "reorder_point": 100, "order_qty": 100,  "initial": 200},
    "TCBS":            {"cost": _cost("TCBS"),           "shelf_life": 90, "reorder_point": 50, "order_qty": 50,  "initial": 100},
    "MTM":             {"cost": _cost("MTM"),            "shelf_life": 30, "reorder_point": 50,  "order_qty": 50,   "initial": 100},

    "Aerobe_Blood_culture_bottles": {"cost": _cost("Aerobe_Blood_culture_bottles"), "shelf_life": 30, "reorder_point": 1500, "order_qty": 3000, "initial": 5000,},
    "Anerobe_Blood_culture_bottles": {"cost": _cost("Anerobe_Blood_culture_bottles"), "shelf_life": 30, "reorder_point": 500, "order_qty": 3000, "initial": 2500,},

}

_NO_ORDER_INFO = {"minimum_order_qnty": None, "plates_per_order": None, "order_frequency": None}


def _build_media_config() -> dict:
    cfg = {}
    for media, details in base_media_config.items():
        info = {**_NO_ORDER_INFO, **real_world_media_orders.get(media, {})}
        units = info.get("standing_units") or info["minimum_order_qnty"]
        plates_per_unit = info["plates_per_order"]
        order_qty = units * plates_per_unit if units is not None and plates_per_unit is not None else details["order_qty"]
        freq = info["order_frequency"]
        cfg[media] = {
            **details,
            "cost": float(details["cost"]),   # USD per plate/bottle, straight from MEDIA_PRICING
            "order_qty": order_qty,
            # BOTH mechanisms stay active: the shortage trigger is no longer switched off by a standing order.
            "reorder_point": details.get("reorder_point"),
            "order_frequency": freq,
            "standing_order_qty": order_qty if freq else None,
            "standing_order_interval_days": freq,
        }
    return cfg


MEDIA_CONFIG = _build_media_config()