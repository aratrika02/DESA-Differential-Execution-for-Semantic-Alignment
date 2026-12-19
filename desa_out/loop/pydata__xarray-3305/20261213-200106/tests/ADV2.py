from desa_obs import case, observe
import numpy as np
import xarray as xr


def make():
    return xr.Dataset(
        {"a": ("x", np.arange(1.0, 7.0), {"units": "K"})},
        coords={"g": ("x", [1, 1, 1, 2, 2, 2])},
        attrs={"title": "t"},
    )


def kept():
    out = make().groupby("g").quantile(0.5, keep_attrs=True)
    observe("grouped_values", out["a"].values.tolist())
    return dict(out["a"].attrs)


def default():
    out = make().groupby("g").quantile(0.5)
    return dict(out["a"].attrs)


case("grouped_var_attrs", kept)
case("grouped_default_var_attrs", default)
