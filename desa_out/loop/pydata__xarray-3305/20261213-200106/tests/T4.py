from desa_obs import case, observe
import xarray as xr

def array_attrs():
    da = xr.DataArray([0, 0], dims="x", attrs={"units": "K"})
    with xr.set_options(keep_attrs=True):
        return dict(da.quantile(0.9, dim="x").attrs)

def dataset_attrs():
    ds = xr.Dataset({"a": ("x", [0, 0], {"units": "K"})}, attrs={"title": "t"})
    with xr.set_options(keep_attrs=True):
        out = ds.quantile(0.9, dim="x")
    observe("variable_attrs", dict(out["a"].attrs))
    return dict(out.attrs)

case("array_attrs", lambda: array_attrs())
case("dataset_attrs", lambda: dataset_attrs())
