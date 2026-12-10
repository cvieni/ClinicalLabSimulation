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

SBA_UNIT_COST = 1.0  # Sheep's Blood Agar baseline unit cost (1.0x; set to actual $ per plate if desired)

# SOURCES FOR MEDIA COSTS ---------------------------
# Hardy A10BX, 100 plates (Cenmed): https://cenmed.com/blood-agar-5-15x100mm-plate-c08-0440-040
# BD TSA II 221261 (Fisher US): https://punchout.fishersci.com/shop/products/bbl-prepared-plated-media-trypticase-soy-agar-tsa-ii-sheep-blood/p-4766035
# BD TSA II 221261 (Fisher Canada): https://www.fishersci.ca/shop/products/bbl-prepared-plated-media-trypticase-soy-agar-tsa-ii-sheep-blood/p-4766035
# BD TSA II plate size (Thomas Scientific): https://www.thomassci.com/p/bbl-trypticase-soy-agar-with-5-sheep-blood-tsa-ii
# BD TSA II shelf life: https://preview.fishersci.com/shop/products/bbl-prepared-plated-media-trypticase-soy-agar-tsa-ii-sheep-blood/B21261X
# Remel blood agar R01200 and R01202 (Fisher): https://beta.fishersci.com/shop/products/blood-agar-tsa-sheep-blood-medium-1/p-4523608
# Remel blood agar plate size and fill volume: https://www.fishersci.com/shop/products/blood-agar-tsa-sheep-blood-medium/r01200
# Hardy E14BX (Amerigo Scientific): https://www.amerigoscientific.com/chocolate-agar-gc-agar-base-with-1-bovine-hemoglobin-and-koenzyme-supplement-for-fastidious-bacteria-15x100mm-plate-item-59036.html
# Hardy E14, 10-pack (Cenmed): https://cenmed.com/chocolate-agar-gc-agar-base-with-1-bovine-hemoglobin-and
# Remel chocolate agar R01302 (Fisher): https://preview.fishersci.com/shop/products/chocolate-agar-medium/p-4523095
# Hardy G35BX (VWR): https://b2b-us.vwr.com/store/product/11042967/null
# Hardy G35, 10-pack (Cenmed): https://cenmed.com/macconkey-agar-15x100mm-plate-c08-0439-636
# Remel MacConkey R01550 and R01552 (Fisher US): https://punchout.fishersci.com/shop/products/macconkey-agar-medium/p-4523405
# Remel MacConkey R01550 (Fisher Canada): https://fishersci.ca/shop/products/macconkey-agar-medium/p-4523405
# Fisher list-price notice: https://www.fishersci.com/shop/products/macconkey-agar-medium/R01550
# BD CHROMagar Orientation 215081 (Fisher): https://www.fishersci.com/shop/products/bd-bbl-prepared-plated-chromagar-orientation-media-2/B215081
# BD CHROMagar MRSA II 215228 (Fisher): https://www.fishersci.com/shop/products/bbl-prepared-plated-media-chromagar-mrsa-ii/22350783
# BD CHROMagar MRSA II shelf life: https://www.bd.com/en-sea/products-and-solutions/products/product-page.215229
# CHROMagar dehydrated format: https://www.fishersci.com/shop/products/chromagar-mastitis-2x5l/501947646
# Refrigerated shipping fee (Thomas Scientific): https://www.thomassci.com/p/blood-agar-plate-5-sheep-blood-in-tryptic-soy-agar-tsa-base1
# Fisher and Apogent (Remel) merger, 2004: https://www.rapidmicrobiology.com/archived-news?id=131h0
# Thermo Fisher sale of its microbiology business to Astorg: https://www.medtechdive.com/news/thermo-fisher-closes-11b-sale-of-microbiology-unit-to-pe-firm/827811/

MEDIA_COST_MULTIPLIERS = {
    "Blood_Agar":     1.0,
    "Chocolate_Agar": 1.2,
    "MacConkey":      1.0,
    "CNA_Agar":       1.3,
    "ChromeAgar":     2.5,
    "GN_Broth":       1.5,
    "ThayerMartin":   2.0,
    "CT-SMAC":        2.2,
    "HE_Agar":        1.4,
    "Campy_CVA":      2.0,
    "BCSA_Agar":      2.5,
    "TCBS":           1.8,
    "MTM":            2.0,
}


real_world_media_orders = {
    "Blood_Agar":     {"minimum_order_qnty": 80, "plates_per_order": 67, "order_frequency": 7},
    "MacConkey":      {"minimum_order_qnty": 50, "plates_per_order": 30, "order_frequency": 7},
    "CNA_Agar":       {"minimum_order_qnty": 50, "plates_per_order": 18, "order_frequency": 30},
    "Chocolate_Agar": {"minimum_order_qnty": 32, "plates_per_order": 35, "order_frequency": 30},
    "ThayerMartin":   {"minimum_order_qnty": 6,  "plates_per_order": 8,  "order_frequency": None},
    "ChromeAgar":     {"minimum_order_qnty": 30,  "plates_per_order": 30,  "order_frequency": None},
    "GN_Broth":       {"minimum_order_qnty": 20, "plates_per_order": 15, "order_frequency": None},
    "CT-SMAC":        {"minimum_order_qnty": 74, "plates_per_order": 80, "order_frequency": None},
    "TCBS":           {"minimum_order_qnty": 4,  "plates_per_order": 7,  "order_frequency": None},
}

base_media_config = {
    "Blood_Agar":      {"cost": 1.0, "shelf_life": 90, "reorder_point": 9600, "order_qty": 13500, "initial": 16400},
    "Chocolate_Agar":  {"cost": 1.0, "shelf_life": 60, "reorder_point": 5400, "order_qty": 7500,  "initial": 9200},
    "MacConkey":       {"cost": 1.0, "shelf_life": 60, "reorder_point": 5400, "order_qty": 7500,  "initial": 9200},
    "CNA_Agar":        {"cost": 1.0, "shelf_life": 60, "reorder_point": 4000, "order_qty": 5600,  "initial": 6800},
    "ChromeAgar":      {"cost": 2.0, "shelf_life": 60, "reorder_point": 3220, "order_qty": 56,  "initial": 5470},
    "GN_Broth":        {"cost": 1.0, "shelf_life": 150, "reorder_point": 1500,  "order_qty": 1000,   "initial": 2500}, # fastidious organism broth
    "ThayerMartin":    {"cost": 1.0, "shelf_life": 60, "reorder_point": 120,   "order_qty": 100,    "initial": 200},
    "CT-SMAC":         {"cost": 1.0, "shelf_life": 30, "reorder_point": 1000, "order_qty": 1000,  "initial": 1200},
    # "FastidiousBroth": {"cost": 1.0, "shelf_life": 150, "reorder_point": 420,  "order_qty": 195,  "initial": 710},

    "HE_Agar":         {"cost": 1.0, "shelf_life": 30, "reorder_point": 9000, "order_qty": 1100,  "initial": 1500},
    "Campy_CVA":       {"cost": 1.0, "shelf_life": 30, "reorder_point": 900, "order_qty": 1100,  "initial": 1500},
    "BCSA_Agar":       {"cost": 1.0, "shelf_life": 30, "reorder_point": 100, "order_qty": 100,  "initial": 200},
    "TCBS":            {"cost": 1.0, "shelf_life": 90, "reorder_point": 50, "order_qty": 50,  "initial": 100},
    "MTM":             {"cost": 1.0, "shelf_life": 30, "reorder_point": 50,  "order_qty": 50,   "initial": 100},
    # "IMA":             {"cost": 1.0, "shelf_life": 20, "reorder_point": 10,   "order_qty": 10,    "initial": 15},

    "Aerobe_Blood_culture_bottles": {"cost": 1.0, "shelf_life": 30, "reorder_point": 1500, "order_qty": 3000, "initial": 5000,},
    "Anerobe_Blood_culture_bottles": {"cost": 1.0, "shelf_life": 30, "reorder_point": 500, "order_qty": 3000, "initial": 2500,},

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
        mult = MEDIA_COST_MULTIPLIERS.get(media, details.get("cost", 1.0))
        cfg[media] = {
            **details,
            "cost": float(SBA_UNIT_COST * mult),
            "order_qty": order_qty,
            # BOTH mechanisms stay active: the shortage trigger is no longer switched off by a standing order.
            "reorder_point": details.get("reorder_point"),
            "order_frequency": freq,
            "standing_order_qty": order_qty if freq else None,
            "standing_order_interval_days": freq,
        }
    return cfg


MEDIA_CONFIG = _build_media_config()