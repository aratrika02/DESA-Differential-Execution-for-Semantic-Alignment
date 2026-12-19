from desa_obs import case, observe
import xarray as xr

def quantile_attrs():
    da = xr.DataArray([[0, 4], [4, 8]], dims=("x", "y"), attrs={"units": "K", "long_name": "temperature", "revision": 2})
    out = da.quantile([0.25, 0.75], dim=["x"], keep_attrs=True)
    observe("dims", list(out.dims))
    observe("quantile_coord", out.coords["quantile"].values.tolist())
    observe("values", out.values.tolist())
    return dict(out.attrs)

case("vector_attrs", lambda: quantile_attrs())
