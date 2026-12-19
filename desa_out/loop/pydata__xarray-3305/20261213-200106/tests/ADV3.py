from desa_obs import case, observe
import numpy as np
import xarray as xr


def make():
    return xr.Dataset(
        {
            "a": (("x", "y"), np.arange(6.0).reshape(2, 3), {"units": "K"}),
            "s": (("x", "y"), np.array([["p", "q", "r"], ["t", "u", "v"]]), {"k": "v"}),
            "sc": ((), 3.0, {"u": "s"}),
        },
        attrs={"title": "t"},
    )


def kept():
    out = make().quantile(0.5, dim=["x", "y"], numeric_only=True, keep_attrs=True)
    observe("has_string_var", "s" in out.data_vars)
    observe("a_value", float(out["a"].values))
    observe("scalar_attrs", dict(out["sc"].attrs))
    return dict(out["a"].attrs)


def default():
    out = make().quantile(0.5, dim=["x", "y"], numeric_only=True)
    return dict(out["a"].attrs)


case("a_attrs", kept)
case("a_default_attrs", default)
