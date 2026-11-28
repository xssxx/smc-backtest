from smc import system1, system2, system3, system4

SYSTEMS = {"system1": system1, "system2": system2, "system3": system3, "system4": system4}


def params_from(module, values: dict):
    """Build a Params from loose values (e.g. JSON / CSV), coercing to each field's default type."""
    defaults = module.Params()
    kwargs = {}
    for k, v in values.items():
        if not hasattr(defaults, k):
            continue
        kind = type(getattr(defaults, k))
        kwargs[k] = v in (True, "True", "true", 1, "1") if kind is bool else kind(v)
    return module.Params(**kwargs)
