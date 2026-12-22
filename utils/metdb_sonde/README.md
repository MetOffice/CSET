# Standalone MetDB SONDE converter

Run with the MetDB SSS Python 3.12 environment:

```bash
/data/apps/sss/environments/default-current/bin/python \
  utils/metdb_sonde/metdb_sonde.py \
  --station 03808 \
  --start 2026-12-02 \
  --end 2026-12-02 \
  --output-dir /path/to/output
```

Retrieval uses `SONDE`, `SELECT 2`, and a 3500-level request that covers the
tested complete profiles while keeping the MetDB payload within the working
request limit. `LEVL_RPLTN_CONT` is checked against this capacity so a truncated
report fails explicitly. The converter remains independent of CSET workflow and
plotting modules. Native level wind speed/direction and vector components are
preserved when supplied by the SONDE record; missing wind fields remain masked.
