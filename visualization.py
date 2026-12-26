from matplotlib.figure import Figure
import pandas as pd
from modules.raid_calculations import capacity_breakdown_gb


def _finalize(fig: Figure, save_path: str = None) -> Figure:
    fig.tight_layout()
    if save_path:
        fig.savefig(save_path, dpi=150)
    return fig


def plot_iot_dual(df: pd.DataFrame, ax=None, save_path: str = None) -> Figure:
    _ = ax
    fig = Figure(figsize=(8.2, 3.8), dpi=100)
    ax1 = fig.add_subplot(121)
    ax2 = fig.add_subplot(122)
    if not df.empty:
        g = df.groupby("RAID", as_index=False)[["ReliabilityAfter_pct", "IOPS_effective"]].mean()
        ax1.bar(g["RAID"], g["ReliabilityAfter_pct"], color="#2e8b57")
        ax1.set_ylim(0, 105)
        ax2.bar(g["RAID"], g["IOPS_effective"], color="#1f77b4")
    ax1.set_title("Reliability vs RAID (%)")
    ax2.set_title("Average IOPS vs RAID")
    return _finalize(fig, save_path)


def plot_raid_comparison(df: pd.DataFrame, metric: str = "TotalTime_s", ax=None, save_path: str = None) -> Figure:
    fig = Figure(figsize=(5.5, 3.6), dpi=100)
    target = ax if ax is not None else fig.add_subplot(111)
    if not df.empty and metric in df.columns:
        g = df.groupby("RAID", as_index=False)[metric].mean()
        target.bar(g["RAID"], g[metric], color="#673ab7")
    target.set_title(f"RAID vs {metric}")
    return _finalize(fig, save_path)


def plot_capacity_breakdown(num_disks: int, disk_size_gb: float, raid_level: str, ax=None, save_path: str = None) -> Figure:
    fig = Figure(figsize=(5.0, 3.6), dpi=100)
    target = ax if ax is not None else fig.add_subplot(111)
    parts = capacity_breakdown_gb(num_disks, disk_size_gb, raid_level)
    labels = [k for k, v in parts.items() if v > 0]
    sizes = [v for v in parts.values() if v > 0]
    target.pie(sizes, labels=labels, autopct="%1.1f%%", startangle=140)
    target.set_title(f"Capacity Breakdown ({raid_level})")
    return _finalize(fig, save_path)


def plot_time_vs_size(results_list: list, ax=None, save_path: str = None) -> Figure:
    fig = Figure(figsize=(5.5, 3.6), dpi=100)
    target = ax if ax is not None else fig.add_subplot(111)
    if results_list:
        sizes = [r.get("TotalBlocks", 0) for r in results_list]
        times = [r.get("TotalTime_s", 0.0) for r in results_list]
        target.plot(sizes, times, marker="o", color="#d84315")
    target.set_xlabel("Blocks")
    target.set_ylabel("TotalTime_s")
    target.set_title("Data Size vs Time")
    return _finalize(fig, save_path)