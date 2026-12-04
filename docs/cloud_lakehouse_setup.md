# Shared cloud lakehouse (Postgres catalog + S3 bucket)

By default the notebooks use a **local** lake (`./lake`), one copy per person. This guide sets up one **shared** lake for the whole team.

DuckLake keeps its two parts separately, so each goes to a free cloud service:

| Part | What it holds | Service used here |
|---|---|---|
| **Catalog** | schemas, tables, snapshots, file lists | **Supabase** (hosted PostgreSQL) |
| **Data files** | the Parquet files | **Cloudflare R2** (S3-compatible bucket) |

```
 each teammate's notebook ──▶ pyducklake/DuckDB ──▶ Supabase Postgres (metadata)
                                      └───────────▶ R2 bucket      (Parquet)
```

> **Status:** the notebooks already contain the cloud code path (`LAKE_MODE=cloud`). It has **not been tested against real Supabase/R2 accounts yet**, because the accounts do not exist yet. The first run in section 5 is that test. Free-tier limits change, so check each service's pricing page before you rely on a number.

The CCTV **images stay local** (course Drive link). The lake stores only the manifest and tables, about 20 MB.

## 1. Who does what

- **Owner (one person, suggest DE1):** does sections 2 to 4, runs the first load, shares the credentials.
- **Everyone else:** does section 6 only.

## 2. Create the catalog (Supabase)

1. Sign up at https://supabase.com and create a project. Pick the region closest to Bangkok (Southeast Asia, Singapore). Set a **database password** and keep it: letters and digits only, no spaces or quotes.
2. Open the project, click **Connect**, and choose the **Session pooler** connection (port **5432**). Copy these values:
   - `PG_HOST`: `aws-0-<region>.pooler.supabase.com`
   - `PG_PORT`: `5432`
   - `PG_USER`: `postgres.<project-ref>` (the user includes the project ref and a dot)
   - `PG_DATABASE`: `postgres`
   - `PG_PASSWORD`: the password from step 1
3. Why the session pooler: the direct host (`db.<ref>.supabase.co`) is IPv6-only on the free plan, and many home and university networks have no IPv6. The session pooler works over IPv4 and keeps one session per connection, which DuckLake needs. **Do not use the transaction pooler (port 6543).**
4. Supabase may pause a free project after a period of inactivity. If the first connection fails, open the dashboard and restore the project.

The dashboard layout changes over time. If a menu name differs, look for the connection string under **Project Settings → Database**.

> Using Neon instead: create a project and database, turn **connection pooling off**, and use its direct host (no `-pooler`) with port 5432. The `.env` keys are the same.

## 3. Create the bucket (Cloudflare R2)

1. Sign up at https://dash.cloudflare.com and open **R2 Object Storage**. R2 may ask for a payment method even for the free tier. If you do not want that, use Backblaze B2 instead (same steps, endpoint `s3.<region>.backblazeb2.com`).
2. Create a bucket, for example `cctv-lakehouse`. Keep it **private**.
3. Open **Manage R2 API Tokens** and create a token with **Object Read & Write**, limited to that bucket.
4. Note: **Account ID**, **Access Key ID**, **Secret Access Key** (shown once).
5. The endpoint is `https://<ACCOUNT_ID>.r2.cloudflarestorage.com`. The region is `auto`.

## 4. Write the credentials file

In the `dsde/` folder copy the template and fill it in:

```bash
cp .env.example .env        # Windows PowerShell: Copy-Item .env.example .env
```

```
LAKE_MODE=cloud
PG_HOST=aws-0-<region>.pooler.supabase.com
PG_PORT=5432
PG_DATABASE=postgres
PG_USER=postgres.<project-ref>
PG_PASSWORD=...
S3_ENDPOINT=https://<ACCOUNT_ID>.r2.cloudflarestorage.com
S3_BUCKET=cctv-lakehouse
S3_PREFIX=cctv-lake
S3_REGION=auto
S3_ACCESS_KEY_ID=...
S3_SECRET_ACCESS_KEY=...
```

- `.env` is git-ignored. **Never commit it, paste it in Discord, or put it in a notebook.**
- Avoid spaces and quotes in the Postgres password. It goes into a libpq connection string.
- **Every teammate must use the same `S3_BUCKET` and `S3_PREFIX`.** The catalog stores the data path, and a different value raises `DATA_PATH parameter ... does not match`.

## 5. First run (this is the test)

1. Open `1_data_engineering/00_setup/lake_setup.ipynb`, kernel: the repo's `.venv`, run all cells.
   - The setup cell must print `Mode    : cloud`.
   - The smoke test must print `pyducklake smoke test: PASS`.
   - The first run downloads the DuckDB extensions `postgres`, `httpfs` and `ducklake` (a few MB).
2. Run `1_data_engineering/01_cctv/bronze_silver_ingest.ipynb` (needs the local dataset, see README 2.3).
3. Check the result:
   - `flow()` shows 100 / 61,319 / 100 / 61,319 rows (same as local).
   - The R2 dashboard shows Parquet files under `cctv-lake/`.
   - Supabase **Table Editor** shows the `ducklake_*` metadata tables.

If something fails, see section 8, then send the traceback to the owner.

## 6. Teammates: join the shared lake

```bash
git pull
# make sure your .venv is set up (README section 2)
cp .env.example .env     # then paste the credentials the owner sent you privately
```

Open any notebook. The setup cell connects to the shared lake. To only **read**:

```python
catalog = ...   # created by the setup cell
flow()                                                      # row counts per table
catalog.load_table(("silver", "image_manifest")).scan().to_pandas()
```

You do **not** need to re-run notebooks `lake_setup` and `bronze_silver_ingest`. Only run `bronze_silver_ingest` again if the owner asks.

## 7. Team rules for a shared lake

- **One writer per table.** Gantt owner writes that table (DE writes bronze and silver, DS2 writes `silver.detections`, and so on). Everyone may read any table.
- Do not run the same ingest notebook at the same time as someone else. Two commits on the same table can conflict (pyducklake raises `CommitFailedError`). Wait and run again.
- `RESET = True` is blocked in cloud mode on purpose. Never drop or overwrite tables you do not own.
- Never delete files in the bucket by hand. DuckLake tracks them in the catalog.
- Time travel is your safety net: `scan().with_snapshot(id)` reads an earlier state (see notebook `bronze_silver_ingest`, step 8).
- To work **offline or experiment safely**, set `LAKE_MODE=local` in `.env`. You get a private lake in `./lake`.
- When the course ends: rotate or delete the Supabase database password and the R2 token.

## 8. Troubleshooting

| Problem | Fix |
|---|---|
| `missing in .env / environment: [...]` | Fill the listed variables in `.env`. The file must sit in `dsde/`, next to `README.md`. |
| Timeout on first connect | The Supabase project is paused or waking up. Restore it in the dashboard, then run the cell again. |
| `connection refused` / host not found / `Network is unreachable` | You used the direct `db.<ref>.supabase.co` host (IPv6 only). Use the **session pooler** host, port 5432. The code already sets `sslmode=require`. |
| `Tenant or user not found` | `PG_USER` must be `postgres.<project-ref>`, not just `postgres`. |
| Errors about prepared statements or odd failures | You are on the transaction pooler (port 6543). Switch to the session pooler, port 5432. |
| `password authentication failed` | Re-copy the password. Special characters can break the libpq string, so reset it to letters and digits. |
| `HTTP 403` / `SignatureDoesNotMatch` | Wrong key, wrong bucket, or the token is not limited to this bucket with write access. For R2 keep `S3_REGION=auto`. |
| `DATA_PATH parameter ... does not match` | A teammate has a different `S3_BUCKET` or `S3_PREFIX`. All values must be identical. |
| `Extension "postgres"/"httpfs" ... could not be downloaded` | Network problem. Retry. Extensions are cached after the first download. |
| Slow queries | Each query crosses the internet. Do heavy work on a pandas copy: `df = table.scan().to_pandas()`. |
| Want to go back to local | Set `LAKE_MODE=local` (or delete the line) and run `lake_setup` then `bronze_silver_ingest`. |

## 9. How it works (for the report)

- `LAKE_MODE=cloud` makes the setup cell attach DuckLake with a Postgres catalog and an `s3://` data path. pyducklake passes the S3 settings to DuckDB (`s3_endpoint`, keys, `s3_url_style=path`).
- Everything else (schemas, ingest guards, transforms, snapshots, time travel) is identical in local and cloud mode, so the notebooks do not change.
- Security: credentials only in `.env` (git-ignored), bucket private, token scoped to one bucket.
