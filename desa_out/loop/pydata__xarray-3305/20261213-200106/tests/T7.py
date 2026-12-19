from desa_obs import case, observe
import xarray as xr

def quantile_attrs():
    ds = xr.Dataset({"a": ("x", [0, 1], {"units": "K"}), "b": ("y", [2, 3], {"units": "m"})}, coords={"x": [10, 20]}, attrs={"title": "t"})
    out = ds.quantile(0.5, dim="x", keep_attrs=False)
    observe("reduced_attrs", dict(out["a"].attrs))
    observe("dataset_attrs", dict(out.attrs))
    observe("has_reduced_coord", "x" in out.coords)
    observe("quantile_coord", out.coords["quantile"].values.tolist())
    return dict(out["b"].attrs)

case("untouched_attrs", lambda: quantile_attrs())
