from desa_obs import case, observe
import numpy as np
import xarray as xr


def make():
    return xr.DataArray(
        np.arange(6.0).reshape(2, 3),
        dims=("x", "y"),
        coords={"y": [1, 2, 3]},
        name="temp",
        attrs={"units": "K", "note": "n"},
    )


def mean_attrs():
    return dict(make().mean("x", keep_attrs=True).attrs)


def ds_mean():
    ds = xr.Dataset({"a": (("x", "y"), np.arange(6.0).reshape(2, 3), {"units": "K"})}, attrs={"title": "t"})
    return dict(ds.mean("x", keep_attrs=True)["a"].attrs)


def quantile_attrs():
    out = make().quantile(0.5, dim="x", keep_attrs=True)
    observe("q_name", out.name)
    observe("q_dims", list(out.dims))
    observe("q_values", out.values.tolist())
    return dict(out.attrs)


def ds_quantile():
    ds = xr.Dataset({"a": (("x", "y"), np.arange(6.0).reshape(2, 3), {"units": "K"})}, attrs={"title": "t"})
    return dict(ds.quantile(0.5, dim="x", keep_attrs=True)["a"].attrs)


case("mean_attrs", mean_attrs)
case("ds_mean_var_attrs", ds_mean)
case("quantile_attrs", quantile_attrs)
case("ds_quantile_var_attrs", ds_quantile)
