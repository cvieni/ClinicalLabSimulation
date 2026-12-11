# Shift staffing profiles (Tech availability multiplier throughout the day)
# Separate Weekday vs. Weekend staffing profiles
# tech_general == tech that does general accessioning and plating from specimen

#  ------------- Actual values from the Lab ---------------------
SHIFT_STAFFING_PROFILE = {
    "Weekday": {
        "Shift_1_Day":     {"hours": (7, 15),
                            "tech_accession": 12, "tech_plating": 8, "tech_float_accession": 2, 
                            "tech_blood": 2, "tech_urine": 2,
                            "tech_float_newroutine": 1, "tech_new": 3, 
                            "tech_routine": 5, "tech_stool": 1,  
                            "tech_supervisor": 2,
                            "plating_capacity": 4},
        "Shift_2_Evening": {"hours": (15, 23),
                            "tech_accession": 11, "tech_plating": 6, "tech_float_accession": 1, 
                            "tech_blood": 1, "tech_urine": 1,
                            "tech_float_newroutine": 1, "tech_new": 2, 
                            "tech_routine": 3, "tech_stool": 0,  
                            "tech_supervisor": 0,
                            "plating_capacity": 3},
        "Shift_3_Night":   {"hours": (23, 7),
                            "tech_accession": 6, "tech_plating": 1, "tech_float_accession": 4, 
                            "tech_blood": 1, "tech_urine": 1,
                            "tech_float_newroutine": 2, "tech_new": 0, 
                            "tech_routine": 0, "tech_stool": 0,  
                            "tech_supervisor": 0,
                            "plating_capacity": 2}
    },
    "Weekend": {
        "Shift_1_Day":     {"hours": (7, 15), 
                            "tech_accession": 12, "tech_plating": 8, "tech_float_accession": 2, 
                            "tech_blood": 2, "tech_urine": 2,
                            "tech_float_newroutine": 1, "tech_new": 3, 
                            "tech_routine": 5, "tech_stool": 1,  
                            "tech_supervisor": 0,
                            "plating_capacity": 4},
        "Shift_2_Evening": {"hours": (15, 23),
                            "tech_accession": 10, "tech_plating": 6, "tech_float_accession": 1, 
                            "tech_blood": 1, "tech_urine": 1,
                            "tech_float_newroutine": 1, "tech_new": 1, 
                            "tech_routine": 2, "tech_stool": 0,  
                            "tech_supervisor": 0,
                            "plating_capacity": 1
                            },
        "Shift_3_Night":   {"hours": (23, 7), 
                            "tech_accession": 5, "tech_plating": 1, "tech_float_accession": 4, 
                            "tech_blood": 1, "tech_urine": 1,
                            "tech_float_newroutine": 2, "tech_new": 0, 
                            "tech_routine": 0, "tech_stool": 0,  
                            "tech_supervisor": 0,
                            "plating_capacity": 1}
    }
}

# Length of shift in HOURS ----
Length_of_shift = 8

# Cost per hour 
# (minimum wage in Utah == $7.25 as of 12/9/26)
# Technologist_cost = 10
minimum_wage = 7.25

# Multipliers of staffing vs. minimum wage:
Technologist_multiplier = 1.2
Technician_multiplier = 2.07 # (assume ~15 an hour?)
Supervisor_multiplier = 2.75 #(assume 20 an hour?)

Technologist_cost = minimum_wage * Technologist_multiplier
Technician_cost = minimum_wage * Technician_multiplier
Supervisor_cost = minimum_wage * Supervisor_multiplier

STAFFING_COSTS_PROFILE = {
    # Low Cost - Technologist ($10/hr * 8 hr shift = $80/shift)
    "tech_accession":       Length_of_shift * Technologist_cost,
    "tech_plating":         Length_of_shift * Technologist_cost,
    "tech_float_accession": Length_of_shift * Technologist_cost,
    # Medium Cost - Technician ($15/hr * 8 hr shift = $120/shift)
    "tech_blood":           Length_of_shift * Technician_cost,
    "tech_urine":           Length_of_shift * Technician_cost,
    "tech_new":             Length_of_shift * Technician_cost,
    "tech_routine":         Length_of_shift * Technician_cost,
    "tech_stool":           Length_of_shift * Technician_cost,
    # High Cost - Supervisor/Manager & Tech specialist ($20/hr * 8 hr shift = $160/shift)
    "tech_supervisor":      Supervisor_cost * Length_of_shift,
    "tech_float_newroutine": Supervisor_cost * Length_of_shift,
}