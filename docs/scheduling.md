# Scheduling the automated refresh

The pipeline is a plain CLI; incremental runs merge by line key, so an
accidental double-run loads zero new rows. The KPI report regenerates as
part of every run.

## Linux / macOS (cron) — hourly incremental refresh

```cron
0 * * * * cd /path/to/sales-data-warehouse-pipeline && /usr/bin/python3 run_pipeline.py --mode incremental --input data/raw/data.csv --split-date 2011-06-30 >> output/pipeline.log 2>&1
```

(In production the `--input` would be each new delta extract and no
`--split-date` would be needed; the split flag only demonstrates
incremental loading from the single historical Kaggle file.)

## Windows (Task Scheduler)

```powershell
schtasks /Create /TN "SalesWarehouseIncremental" /SC HOURLY `
  /TR "python C:\path\to\sales-data-warehouse-pipeline\run_pipeline.py --mode incremental --input C:\path\to\data.csv"
```

## Notes

- Run `--mode full` only for the initial build or a deliberate rebuild.
- After each run, check `audit_run_log` (status/counts) and
  `quarantine_rejects` (rows needing source fixes).
