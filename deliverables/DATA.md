# About the data

The data used in this project comes from the **solar station of the Faculty of Sciences of Sfax**: the hourly
export of its 1 kWp photovoltaic plant (one Sungrow microinverter), merged with the on-site weather station and
air-quality sensor, from 1 January to 31 August 2026.

**This data is not in the repository.** It belongs to the Faculty's solar station and we are not allowed to
publish it on GitHub. Everything else is here: the code, the tests, the SQL questions, the documentation and the
three deliverables. The presentation and the video show results computed from this data.

## If you need the data

Please contact us and we will share it with you directly:

- Mohamed Yassine Abid
- Ahmed Bensalah

You can reach us through the GitHub repository:
[github.com/MohamedYassineAbid/SolarSkies](https://github.com/MohamedYassineAbid/SolarSkies).

## What you will receive

| Folder | Files | Rows | Notes |
|---|---|---|---|
| `before_ays/` | `merged_2026-01.csv` … `merged_2026-06.csv` | 4,344 | schema v1, 25 columns |
| `after_ays/` | `merged_2026-07.csv`, `merged_2026-08.csv` | 1,488 | schema v2, 26 columns (adds `PV_imputed`) |

In total: 8 CSV files, 5,832 hourly rows, about 1.8 MB. The columns are described in
[docs/data-dictionary.md](../docs/data-dictionary.md).

## Where to put it

Copy both folders into `data/raw/` at the root of the project:

```
data/raw/before_ays/merged_2026-01.csv ... merged_2026-06.csv
data/raw/after_ays/merged_2026-07.csv  ... merged_2026-08.csv
```

Then follow the installation guide (`1-installation-guide.pdf`, section 4.4 onwards). Without these files, the
tests that need the data are skipped and the pipeline has nothing to load; the rest of the project still installs
and runs.
