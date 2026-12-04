# dataprep · camera districts

`assign_district.py` adds the Bangkok district (khet) to each of the 100 CCTV cameras and fixes the English location text. It reads `cctv_info.csv` and writes two CSV files in this folder.

This is data prep outside the lake pipeline, so it is a script and not a numbered notebook (see the main README, section 6).

## Run

From the repo root, with the `.venv` active (`geopandas` is in `requirements.txt`):

```bash
python 1_data_engineering/06_dataprep/assign_district.py --download
```

`--download` fetches the district boundary file (266 MB) into `1_data_engineering/06_dataprep/geo/` the first time. After that, run it without the flag.

| Flag | Default | Use |
|---|---|---|
| `--input` | same lookup as the notebooks: `CCTV_DATA_DIR`, `dsde/data/`, `../data/` | path to `cctv_info.csv` |
| `--boundary` | `1_data_engineering/06_dataprep/geo/geoBoundaries-THA-ADM2.geojson` | use a boundary file you already have |
| `--download` | off | download the boundary file if it is missing |
| `--outdir` | `1_data_engineering/06_dataprep/` | where to write the CSV files |

The script checks its result before it writes: every camera falls in a Bangkok district, no English location is null, `"0"` or `connect BMAcctv`, and the camera and image totals match the input (100 cameras, 61,319 images).

`1_data_engineering/06_dataprep/geo/` and `*.geojson` are git-ignored. The boundary file is over GitHub's 100 MB limit, so never commit it.

## Output

**`cctv_info_with_district.csv`**: one row per camera. It has all columns of `cctv_info.csv` plus:

| Column | Meaning |
|---|---|
| `district_en` | district the camera is in (English name, as in geoBoundaries) |
| `dist_to_border_m` | distance from the camera to its district border, in metres |
| `nearest_other_district_en` | the closest other district. If the camera is on the border, it may belong here instead |
| `near_border` | `True` if `dist_to_border_m` < 30 m |

`location_en` and `location_detail_en` are cleaned (see below). The Thai columns are unchanged.

**`cctv_by_district.csv`**: one row per district, all 50 (districts without cameras have 0):

| Column | Meaning |
|---|---|
| `district_en` | district |
| `cameras` | number of cameras |
| `images` | sum of `image_count` |
| `near_border_cameras` | cameras within 30 m of the border |
| `camera_ids` | space-separated camera ids (empty when `cameras` is 0) |

Current result: the cameras are in 19 of the 50 districts. The most are in Chatuchak (16), Dusit (13) and Phra Nakhon (11).

## How it works

1. **District**: point-in-polygon. Each camera's `latitude`/`longitude` is matched to the polygon of one of the 50 Bangkok districts. The boundary file has no province field, so the 50 districts are picked by name (`BANGKOK_DISTRICTS`).
2. **Near border**: distances are computed in UTM zone 47N (EPSG:32647). Many Bangkok district borders follow roads, and cameras sit on roads, so a camera close to the border can be in either district.
3. **English text**: the Thai `location` matches the coordinates, but `location_en` is wrong in many rows. For example, camera 1188 is "จุดตัดถนนพุทธมณฑลสาย 2" (Thawi Watthana) but was labelled "Ratchathewi Intersection". The `FIX` dict in the script rewrites 54 cameras from the Thai:
   - 4 `connect BMAcctv` placeholders
   - 1 null (camera 1589) and 3 `"0"` details (576, 1368, 546)
   - 46 rows where the English disagrees with the Thai

   Double spaces are collapsed in all rows. The Thai text in the source is cut off at about 28 characters, so English that already agrees with the Thai is kept, because it has more detail.

To change a translation, edit `FIX` and run the script again.

## Limits

- **21 cameras are within 30 m of a border.** Their district is a best guess and has not been checked one by one. Filter on `near_border` if this matters for your analysis.
- **The English fixes were translated by hand and have not been reviewed by a native speaker.** Some Thai text is too truncated to translate fully: camera 1188 has no inbound/outbound direction, and camera 1368 has an unknown "Rama ..." road.
- The boundary data is from 2019 (geoBoundaries build of December 2023). District borders in Bangkok have not changed since, but check this if you use it for newer data.

## Data source and credit

District boundaries: [geoBoundaries](https://www.geoboundaries.org/) THA ADM2 (gbOpen), source Royal Thai Survey Department / OCHA ROAP, licensed [CC BY 3.0 IGO](https://creativecommons.org/licenses/by/3.0/igo/). Credit it in reports and dashboards that use these districts:

> District boundaries: geoBoundaries (Royal Thai Survey Department, OCHA ROAP), CC BY 3.0 IGO.
