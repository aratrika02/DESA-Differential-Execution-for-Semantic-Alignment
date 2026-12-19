from desa_obs import case, observe
import numpy as np
import xarray as xr


def make_ds():
    da = xr.DataArray(
        np.arange(6.0).reshape(2, 3),
        dims=("x", "y"),
        attrs={"units": "K", "note": "n"},
    )
    return da.to_dataset(name="v")


def kept():
    out = make_ds().quantile(0.5, dim="x", keep_attrs=True)
    observe("ds_values", out["v"].values.tolist())
    observe("ds_dims", list(out["v"].dims))
    return dict(out["v"].attrs)


def default():
    out = make_ds().quantile(0.5, dim="x")
    return dict(out["v"].attrs)


def mean():
    out = make_ds().mean("x", keep_attrs=True)
    return dict(out["v"].attrs)


case("ds_var_attrs", kept)
case("ds_default_attrs", default)
case("ds_mean_attrs", mean)
