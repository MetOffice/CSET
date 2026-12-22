# Vaisala radiosonde conversion

`proc_radiosonde.py` converts Vaisala MW41 text profiles into CSET-readable,
CF-compliant NetCDF. It intentionally ingests only the variables currently
required by tephigram and trajectory-following diagnostics.

```bash
python utils/proc_radiosonde/proc_radiosonde.py INPUT.txt OUTPUT.nc
python utils/proc_radiosonde/proc_radiosonde.py INPUT.mwx OUTPUT.nc
cfchecker OUTPUT.nc
```

The output contains pressure, temperature, dew point, relative humidity, time,
latitude, longitude, MSL altitude, ascent rate, wind, and launch-relative range
and azimuth when present in the source. Missing wind columns are written as
missing values so the thermodynamic profile remains usable. `.mwx` input uses
the archive's `SynchronizedSoundingData.xml` and derives dewpoint, trajectory
range, and azimuth without extraction to disk.
