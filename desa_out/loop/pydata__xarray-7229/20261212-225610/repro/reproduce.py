import numpy as np
import xarray as xr

time = xr.DataArray(
    np.arange(3),
    dims="time",
    attrs={"standard_name": "time", "long_name": "Time"},
)
air = xr.DataArray(
    np.arange(3.0),
    dims="time",
    coords={"time": time},
    attrs={
        "long_name": "4xDaily Air temperature at sigma level 995",
        "units": "degK",
        "GRIB_name": "TMP",
    },
    name="air",
)
ds = xr.Dataset({"air": air})

expected = {"standard_name": "time", "long_name": "Time"}

print("--- DataArray, keep_attrs=True ---")
res_da = xr.where(True, air, air, keep_attrs=True)
print("time.attrs =", res_da.time.attrs)
print("data attrs =", res_da.attrs)

print("--- Dataset, keep_attrs=True ---")
res_ds = xr.where(True, ds.air, ds.air, keep_attrs=True)
print("time.attrs =", res_ds.time.attrs)

print("--- DataArray, keep_attrs=False (reference) ---")
res_da_false = xr.where(True, air, air, keep_attrs=False)
print("time.attrs =", res_da_false.time.attrs)

print("expected coordinate attrs =", expected)

if res_da.time.attrs != expected or res_ds.time.attrs != expected:
    print("BUG_REPRODUCED")
else:
    print("BUG_NOT_REPRODUCED")
