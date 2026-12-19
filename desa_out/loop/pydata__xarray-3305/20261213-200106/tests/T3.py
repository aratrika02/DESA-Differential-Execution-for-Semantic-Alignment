from desa_obs import case, observe
import xarray as xr

def quantile_attrs():
    ds = xr.Dataset({"a": ("x", [0, 0], {"units": "K"}), "b": ("x", [2, 4], {"units": "m"})}, attrs={"title": "t"})
    out = ds.quantile(0.9, dim="x", keep_attrs=True)
    observe("a_attrs", dict(out["a"].attrs))
    observe("b_attrs", dict(out["b"].attrs))
    return dict(out.attrs)

case("dataset_attrs", lambda: quantile_attrs())
