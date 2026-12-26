import pandas as pd

COLUMNS = [
    "RunID",
    "RAID",
    "NumDisks",
    "BlockSizeKB",
    "TotalBlocks",
    "TotalTime_s",
    "IOPS_effective",
    "Throughput_MBps",
    "UsableCapacity_GB",
    "DiskLoad_IOPS",
    "ReliabilityBefore_pct",
    "ReliabilityAfter_pct",
]


def create_report_df() -> pd.DataFrame:
    return pd.DataFrame(columns=COLUMNS)


def append_run(df: pd.DataFrame, run_info_dict: dict) -> pd.DataFrame:
    row = pd.DataFrame([run_info_dict], columns=COLUMNS)
    return row if df.empty else pd.concat([df, row], ignore_index=True)


def save_report_csv(df: pd.DataFrame, path: str) -> None:
    df.to_csv(path, index=False)


def summary_statistics(df: pd.DataFrame) -> dict:
    if df.empty:
        return {}
    stats = {}
    for col in ["TotalTime_s", "IOPS_effective", "Throughput_MBps", "ReliabilityAfter_pct"]:
        s = pd.to_numeric(df[col], errors="coerce").dropna()
        if not s.empty:
            stats[col] = {
                "mean": round(float(s.mean()), 3),
                "std": round(float(s.std(ddof=0)), 3),
                "min": round(float(s.min()), 3),
                "max": round(float(s.max()), 3),
            }
    return stats