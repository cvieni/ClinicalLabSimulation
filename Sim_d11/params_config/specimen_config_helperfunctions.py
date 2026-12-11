import numpy as np


def _get_loaded_data():
    from params_config.specimen_config_d3 import loaded_data
    return loaded_data


def get_param(key, param_name):
    return _get_loaded_data()[key][param_name]


def get_accession_config(specimen_key):
    return _get_loaded_data()[specimen_key]["accession_time_config"]


def extract_lognormal_config(
    loaded_data: dict,
    specimen_key: str,
    config_key: str = "ttp_config",
) -> dict:
    """Extract Scipy lognormal parameters and bounds strictly from loaded JSON data."""
    sub_config = loaded_data[specimen_key][config_key]
    params = sub_config["params"]

    shape = float(params["shape"])
    scale = float(params["scale"])
    loc = float(params["loc"])

    if scale <= 0:
        raise ValueError(
            f"Invalid scale parameter ({scale}) for specimen '{specimen_key}' in '{config_key}'"
        )

    return {
        "distribution": "lognormal",
        "lognormal_mu": float(np.log(scale)),
        "lognormal_sigma": shape,
        "loc": loc,
        "min_hours": float(sub_config["min_ttp_hrs"]),
        "max_hours": float(sub_config["max_ttp_hrs"]),
    }


def get_shift_label_for_hour(hour: int | float | None) -> str:
    return _SHIFT_NAMES[_shift_idx(hour=hour)]


def get_shift_label_for_time(sim_minutes=None, hour=None) -> str:
    return _SHIFT_NAMES[_shift_idx(sim_minutes=sim_minutes, hour=hour)]

# =======================================
# == Faster Code:
# == Pre-compute Shift times (set as 0,1,2) and then compare to
# == that instead of computing time for each specimen and then re-calculating shift time frame
# =======================================


_SHIFT_INDEX_BY_HOUR = tuple(
    0 if 7 <= h < 15 else (1 if 15 <= h < 23 else 2)
    for h in range(24)
)
_SHIFT_NAMES = ("Day", "Evening", "Night")

# Cache: (id(spec_cfg), tuning_key) -> (day_val, evening_val, night_val)
_TUNING_CACHE: dict[tuple[int, str], tuple] = {}
# Cache: (id(spec_cfg), tuning_key, default_range) -> (day_range, evening_range, night_range)
_RANGE_CACHE: dict[tuple[int, str, tuple | None], tuple] = {}


def _shift_idx(sim_minutes=None, hour=None) -> int:
    if sim_minutes is not None:
        return _SHIFT_INDEX_BY_HOUR[int(sim_minutes // 60) % 24]
    if hour is None:
        return 0
    return _SHIFT_INDEX_BY_HOUR[int(hour) % 24]


def resolve_specimen_tuning_value(spec_cfg, tuning_key, sim_minutes=None, hour=None):
    """O(1) cached lookup of specimen-specific, shift-specific override."""
    if not isinstance(spec_cfg, dict):
        return None
    cache_key = (id(spec_cfg), tuning_key)
    triple = _TUNING_CACHE.get(cache_key)
    if triple is None:
        overrides = spec_cfg.get("tuning_overrides")
        if not overrides:
            triple = (None, None, None)
        else:
            triple = tuple(overrides.get(s, {}).get(tuning_key) for s in _SHIFT_NAMES)
        _TUNING_CACHE[cache_key] = triple
    return triple[_shift_idx(sim_minutes=sim_minutes, hour=hour)]


def _parse_range_entry(override, default_range):
    if override is None:
        return tuple(default_range) if default_range is not None else None
    if isinstance(override, dict):
        if "min" in override and "max" in override:
            return (float(override["min"]), float(override["max"]))
        if "low" in override and "high" in override:
            return (float(override["low"]), float(override["high"]))
    if isinstance(override, (list, tuple)) and len(override) == 2:
        return (float(override[0]), float(override[1]))
    if isinstance(override, (int, float)):
        if default_range is None:
            return None
        factor = float(override)
        return tuple(default_range) if factor <= 0 else (float(default_range[0]) * factor, float(default_range[1]) * factor)
    return tuple(default_range) if default_range is not None else None


def resolve_time_range_override(spec_cfg, tuning_key, sim_minutes=None, default_range=None, hour=None):
    """O(1) cached lookup of (min, max) duration override for a specimen and shift."""
    if not isinstance(spec_cfg, dict):
        return tuple(default_range) if default_range is not None else None
    def_key = tuple(default_range) if default_range is not None else None
    cache_key = (id(spec_cfg), tuning_key, def_key)
    triple = _RANGE_CACHE.get(cache_key)
    if triple is None:
        overrides = spec_cfg.get("tuning_overrides")
        if not overrides:
            parsed_default = def_key
            triple = (parsed_default, parsed_default, parsed_default)
        else:
            triple = tuple(
                _parse_range_entry(overrides.get(s, {}).get(tuning_key), def_key)
                for s in _SHIFT_NAMES
            )
        _RANGE_CACHE[cache_key] = triple
    return triple[_shift_idx(sim_minutes=sim_minutes, hour=hour)]




SPECIMEN_KEY_ALIASES = {
    "Bone": "Bone_Cx",
}


def normalize_specimen_key(specimen_type):
    """Resolve user-friendly specimen aliases to the actual registry keys used in the model."""
    if specimen_type is None:
        return None
    return SPECIMEN_KEY_ALIASES.get(str(specimen_type), str(specimen_type))


def apply_specimen_shift_tuning(specimen_type, shift_label, tuning_key, value):
    """Persist a specimen-type and shift-specific override for later simulation processing."""
    from params_config.specimen_config_d3 import SPECIMEN_TYPES

    specimen_type = normalize_specimen_key(specimen_type)
    if specimen_type not in SPECIMEN_TYPES:
        raise KeyError(f"Unknown specimen type '{specimen_type}' for tuning override.")
    spec_cfg = SPECIMEN_TYPES[specimen_type]
    spec_cfg.setdefault("tuning_overrides", {}).setdefault(shift_label, {})[tuning_key] = value
    _TUNING_CACHE.clear()
    _RANGE_CACHE.clear()
    return spec_cfg


def clear_specimen_shift_tuning(specimen_type, shift_label=None, tuning_key=None):
    """Remove one or more specimen-type and shift-specific overrides."""
    from params_config.specimen_config_d3 import SPECIMEN_TYPES

    specimen_type = normalize_specimen_key(specimen_type)
    if specimen_type not in SPECIMEN_TYPES:
        return
    spec_cfg = SPECIMEN_TYPES[specimen_type]
    tuning_overrides = spec_cfg.get("tuning_overrides") or {}
    if not tuning_overrides:
        return
    if shift_label is None:
        tuning_overrides.clear()
    elif tuning_key is None:
        tuning_overrides.pop(shift_label, None)
    else:
        shift_cfg = tuning_overrides.get(shift_label, {})
        shift_cfg.pop(tuning_key, None)
        if not shift_cfg:
            tuning_overrides.pop(shift_label, None)
    _TUNING_CACHE.clear()
    _RANGE_CACHE.clear()