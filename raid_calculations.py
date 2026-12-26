import math
import numpy as np
import pandas as pd


def rotational_latency_ms(rpm: float) -> float:
    if rpm <= 0:
        raise ValueError("RPM must be > 0.")
    return (60.0 / rpm) * 1000.0 / 2.0


def transfer_time_ms(io_size_bytes: int, transfer_rate_MBps: float) -> float:
    if io_size_bytes <= 0 or transfer_rate_MBps <= 0:
        raise ValueError("IO size and transfer rate must be > 0.")
    return (io_size_bytes / (transfer_rate_MBps * 1024 * 1024)) * 1000.0


def service_time_ms(seek_ms: float, rpm: float, io_size_bytes: int, transfer_rate_MBps: float) -> float:
    return seek_ms + rotational_latency_ms(rpm) + transfer_time_ms(io_size_bytes, transfer_rate_MBps)


def iops_from_service_time(service_time_ms_val: float) -> float:
    if service_time_ms_val <= 0:
        raise ValueError("Service time must be > 0.")
    return 1000.0 / service_time_ms_val


def write_penalty(raid_level: str) -> int:
    return {"RAID 0": 1, "RAID 1": 2, "RAID 5": 4, "RAID 6": 6, "RAID 10": 2}.get(raid_level, 1)


def disk_load(total_iops: float, read_ratio: float, write_ratio: float, raid_level: str) -> float:
    return total_iops * read_ratio + total_iops * write_ratio * write_penalty(raid_level)


def usable_capacity_gb(num_disks: int, disk_size_gb: float, raid_level: str) -> float:
    if num_disks < 2 or disk_size_gb <= 0:
        raise ValueError("Need at least 2 disks and positive disk size.")
    if raid_level == "RAID 0":
        return num_disks * disk_size_gb
    if raid_level in ("RAID 1", "RAID 10"):
        return (num_disks / 2.0) * disk_size_gb
    if raid_level == "RAID 5":
        return (num_disks - 1) * disk_size_gb
    if raid_level == "RAID 6":
        return max(0.0, (num_disks - 2) * disk_size_gb)
    return num_disks * disk_size_gb


def capacity_breakdown_gb(num_disks: int, disk_size_gb: float, raid_level: str) -> dict:
    raw = num_disks * disk_size_gb
    usable = usable_capacity_gb(num_disks, disk_size_gb, raid_level)
    overhead = max(0.0, raw - usable)
    if raid_level in ("RAID 1", "RAID 10"):
        return {"Usable": usable, "Mirrored": overhead, "Parity": 0.0}
    if raid_level in ("RAID 5", "RAID 6"):
        return {"Usable": usable, "Mirrored": 0.0, "Parity": overhead}
    return {"Usable": usable, "Mirrored": 0.0, "Parity": 0.0}


def disks_for_capacity(required_gb: float, disk_size_gb: float) -> int:
    return max(2, math.ceil(required_gb / disk_size_gb))


def disks_for_performance(required_iops: float, iops_per_disk: float) -> int:
    return max(2, math.ceil(required_iops / iops_per_disk))


def interpolate_iot_missing_numpy(df: pd.DataFrame) -> pd.DataFrame:
    cleaned = df.copy()
    for col in cleaned.select_dtypes(include=[np.number]).columns:
        arr = cleaned[col].to_numpy(dtype=float, copy=True)
        if np.isnan(arr).all():
            continue
        mask = np.isnan(arr)
        if mask.any():
            valid_mean = np.nanmean(arr)
            arr[mask] = valid_mean
        cleaned[col] = np.round(arr, 3)
    return cleaned


def compute_iot_reliability(df: pd.DataFrame, raid_level: str) -> dict:
    nums = df.select_dtypes(include=[np.number])
    total = nums.size
    missing = int(nums.isna().sum().sum()) if total else 0
    before = ((total - missing) / total * 100.0) if total else 100.0
    redundancy = {"RAID 0": 0.0, "RAID 1": 0.92, "RAID 5": 0.85, "RAID 6": 0.99, "RAID 10": 0.95}.get(raid_level, 0.0)
    after = min(99.99, (1.0 - (1.0 - before / 100.0) * (1.0 - redundancy)) * 100.0)
    return {"missing_cells": missing, "before_pct": round(before, 2), "after_pct": round(after, 2)}