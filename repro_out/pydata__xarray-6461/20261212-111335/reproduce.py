"""Reproduce: xr.where with a scalar as second argument fails with keep_attrs=True.

Issue: xr.where(xr.DataArray([1, 2, 3]) > 0, 1, 0) raises
    IndexError: list index out of range
when keep_attrs is True (explicitly or via xr.set_options(keep_attrs=True)).
"""
import xarray as xr

cond = xr.DataArray([1, 2, 3]) > 0

reproduced = False

# Scenario 1: keep_attrs passed explicitly
print("--- scenario 1: xr.where(cond, 1, 0, keep_attrs=True) ---")
try:
    result = xr.where(cond, 1, 0, keep_attrs=True)
except IndexError as e:
    print(f"IndexError: {e}")
    reproduced = True
else:
    print(result)

# Scenario 2: keep_attrs enabled globally (as in the issue's traceback)
print("--- scenario 2: xr.set_options(keep_attrs=True); xr.where(cond, 1, 0) ---")
with xr.set_options(keep_attrs=True):
    try:
        result = xr.where(cond, 1, 0)
    except IndexError as e:
        print(f"IndexError: {e}")
        reproduced = True
    else:
        print(result)

# Control: non-scalar second argument works fine
print("--- control: xr.where(cond, xr.DataArray([1, 2, 3]), 0, keep_attrs=True) ---")
try:
    result = xr.where(cond, xr.DataArray([1, 2, 3]), 0, keep_attrs=True)
except IndexError as e:
    print(f"IndexError: {e}")
    reproduced = True
else:
    print(result)

if reproduced:
    print("BUG_REPRODUCED")
else:
    print("BUG_NOT_REPRODUCED")
