import json
import os
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

import numpy as np
import pandas as pd
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

from modules import data_analysis, raid_calculations, raid_simulation, visualization


class RaidApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("BNU Information Storage - IoT RAID Analyzer (Idea 3)")
        self.root.geometry("1120x700")

        self.raw_df = None
        self.clean_df = None
        self.report_df = data_analysis.create_report_df()
        self.last_strip_map = {}
        self.run_history = []
        self.run_id = 0
        self.log_queue = queue.Queue()

        self._build_ui()
        self._poll_logs()

    def _build_ui(self):
        top = tk.Frame(self.root, bg="#17324d", pady=8)
        top.pack(fill=tk.X)
        tk.Label(
            top,
            text="Sensor Data Reliability Analyzer (Idea 3) — Load CSV/TXT, Simulate RAID, Export Reports",
            fg="white",
            bg="#17324d",
            font=("Arial", 12, "bold"),
        ).pack()

        menubar = tk.Menu(self.root)
        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(label="Formulas & Guide", command=self.show_help)
        menubar.add_cascade(label="Help", menu=help_menu)
        self.root.config(menu=menubar)

        body = tk.Frame(self.root)
        body.pack(fill=tk.BOTH, expand=True, padx=8, pady=6)

        left = tk.LabelFrame(body, text="Parameters Panel", padx=8, pady=8)
        left.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 8))

        defaults = [
            ("Num Disks", "4"),
            ("Disk Size (GB)", "200"),
            ("RPM", "15000"),
            ("Seek (ms)", "5.0"),
            ("Transfer (MB/s)", "100.0"),
            ("Workload IOPS", "1200"),
            ("Read %", "70"),
            ("Block Size (KB)", "64"),
            ("Blocks Count", "40"),
        ]
        self.inputs = {}
        for label, val in defaults:
            tk.Label(left, text=label).pack(anchor="w")
            e = tk.Entry(left, width=20)
            e.insert(0, val)
            e.pack(anchor="w", pady=(0, 3))
            self.inputs[label] = e

        tk.Label(left, text="RAID Level").pack(anchor="w")
        self.raid_var = tk.StringVar(value="RAID 6")
        ttk.Combobox(
            left,
            textvariable=self.raid_var,
            values=["RAID 0", "RAID 1", "RAID 5", "RAID 6", "RAID 10"],
            state="readonly",
            width=17,
        ).pack(anchor="w", pady=(0, 6))

        tk.Button(left, text="Generate Sample CSV", command=self.generate_sample, width=20).pack(pady=2)
        tk.Button(left, text="Load Dataset", command=self.load_dataset, width=20).pack(pady=2)
        tk.Button(left, text="Simulate Failure & Rebuild", command=self.rebuild_disk, width=20).pack(pady=2)

        right = ttk.Notebook(body)
        right.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)

        self.calc_box = ScrolledText(right, font=("Consolas", 10))
        right.add(self.calc_box, text="Calculations")

        sim_tab = tk.Frame(right)
        right.add(sim_tab, text="Simulation")
        self.progress = ttk.Progressbar(sim_tab, mode="indeterminate")
        self.progress.pack(fill=tk.X, padx=6, pady=6)
        self.log_box = ScrolledText(sim_tab, font=("Consolas", 9))
        self.log_box.pack(fill=tk.BOTH, expand=True, padx=6, pady=4)

        self.graph_tab = tk.Frame(right)
        right.add(self.graph_tab, text="Graph")

        self.data_box = ScrolledText(right, font=("Consolas", 9))
        right.add(self.data_box, text="Data")
        self.tabs = right

        bar = tk.Frame(self.root, pady=6)
        bar.pack(fill=tk.X, padx=8)
        self.btn_calc = tk.Button(bar, text="Run Calculation", command=self.run_calculation, width=14)
        self.btn_calc.pack(side=tk.LEFT, padx=3)
        self.btn_sim = tk.Button(bar, text="Run Simulation", command=self.start_simulation, width=14)
        self.btn_sim.pack(side=tk.LEFT, padx=3)
        tk.Button(bar, text="Export Report", command=self.export_report, width=13).pack(side=tk.LEFT, padx=3)
        tk.Button(bar, text="Save Log", command=self.save_log, width=10).pack(side=tk.LEFT, padx=3)
        tk.Button(bar, text="Reset", command=self.reset, width=9).pack(side=tk.LEFT, padx=3)

        self.status = tk.StringVar(value="Ready.")
        tk.Label(bar, textvariable=self.status).pack(side=tk.RIGHT, padx=8)

    def _enqueue_log(self, msg: str):
        self.log_queue.put(msg)

    def _poll_logs(self):
        while not self.log_queue.empty():
            self.log_box.insert(tk.END, self.log_queue.get_nowait() + "\n")
            self.log_box.see(tk.END)
        self.root.after(120, self._poll_logs)

    def _params(self) -> dict:
        num_disks = int(self.inputs["Num Disks"].get())
        disk_size = float(self.inputs["Disk Size (GB)"].get())
        rpm = float(self.inputs["RPM"].get())
        seek = float(self.inputs["Seek (ms)"].get())
        transfer = float(self.inputs["Transfer (MB/s)"].get())
        iops = float(self.inputs["Workload IOPS"].get())
        read_pct = float(self.inputs["Read %"].get())
        block_kb = int(self.inputs["Block Size (KB)"].get())
        blocks = int(self.inputs["Blocks Count"].get())

        if num_disks < 2 or disk_size <= 0 or rpm <= 0 or transfer <= 0 or block_kb <= 0 or blocks <= 0:
            raise ValueError("Invalid parameter values. Check minimums and positive numbers.")
        if not (0 <= read_pct <= 100):
            raise ValueError("Read % must be between 0 and 100.")

        return {
            "num_disks": num_disks,
            "disk_size_gb": disk_size,
            "rpm": rpm,
            "seek_ms": seek,
            "transfer_MBps": transfer,
            "total_iops": iops,
            "read_pct": read_pct,
            "write_pct": 100.0 - read_pct,
            "block_kb": block_kb,
            "blocks": blocks,
            "raid_level": self.raid_var.get(),
        }

    def generate_sample(self):
        os.makedirs("data", exist_ok=True)
        rng = np.random.default_rng(42)
        n = 300
        temp = rng.normal(27.0, 3.5, n)
        hum = rng.normal(52.0, 8.0, n)
        temp[rng.choice(n, 25, replace=False)] = np.nan
        hum[rng.choice(n, 20, replace=False)] = np.nan

        df = pd.DataFrame({"timestamp": pd.date_range("2026-01-01", periods=n, freq="h"), "temperature_c": temp.round(2), "humidity_pct": hum.round(2)})
        path = os.path.join("data", "sensor_readings.csv")
        df.to_csv(path, index=False)
        self._set_dataset(df, path)

    def load_dataset(self):
        path = filedialog.askopenfilename(filetypes=[("CSV/TXT", "*.csv *.txt"), ("All", "*.*")])
        if not path:
            return
        try:
            if path.lower().endswith(".csv"):
                df = pd.read_csv(path)
            else:
                with open(path, "r", encoding="utf-8", errors="ignore") as f:
                    df = pd.DataFrame({"log": [line.strip() for line in f if line.strip()]})
            self._set_dataset(df, path)
        except Exception as exc:
            messagebox.showerror("Load Error", str(exc))

    def _set_dataset(self, df: pd.DataFrame, path: str):
        self.raw_df = df
        self.clean_df = raid_calculations.interpolate_iot_missing_numpy(df)
        self.data_box.delete("1.0", tk.END)
        self.data_box.insert(tk.END, f"File: {path} | Rows: {len(df)} | Size: {os.path.getsize(path)} bytes\n\n")
        self.data_box.insert(tk.END, self.clean_df.head(15).to_string(index=False))
        self.status.set(f"Loaded {os.path.basename(path)}")

    def run_calculation(self):
        try:
            p = self._params()
            svc = raid_calculations.service_time_ms(p["seek_ms"], p["rpm"], p["block_kb"] * 1024, p["transfer_MBps"])
            disk_iops = raid_calculations.iops_from_service_time(svc)
            load = raid_calculations.disk_load(p["total_iops"], p["read_pct"] / 100.0, p["write_pct"] / 100.0, p["raid_level"])
            usable = raid_calculations.usable_capacity_gb(p["num_disks"], p["disk_size_gb"], p["raid_level"])
            req_cap = raid_calculations.disks_for_capacity(usable, p["disk_size_gb"])
            req_perf = raid_calculations.disks_for_performance(load, disk_iops)
            rel = raid_calculations.compute_iot_reliability(self.raw_df, p["raid_level"]) if self.raw_df is not None else {"missing_cells": 0, "before_pct": 100.0, "after_pct": 99.0}

            text = (
                f"RAID Level        : {p['raid_level']}\n"
                f"Rotational Lat.   : {raid_calculations.rotational_latency_ms(p['rpm']):.3f} ms\n"
                f"Transfer Time     : {raid_calculations.transfer_time_ms(p['block_kb'] * 1024, p['transfer_MBps']):.3f} ms\n"
                f"Service Time      : {svc:.3f} ms\n"
                f"IOPS / Disk       : {disk_iops:.2f}\n"
                f"Write Penalty     : {raid_calculations.write_penalty(p['raid_level'])}\n"
                f"Disk Load         : {load:.2f} IOPS\n"
                f"Raw Capacity      : {p['num_disks'] * p['disk_size_gb']:.2f} GB\n"
                f"Usable Capacity   : {usable:.2f} GB\n"
                f"Disks (Cap/Perf)  : {req_cap} / {req_perf}\n"
                f"IoT Missing Cells : {rel['missing_cells']}\n"
                f"Reliability %     : {rel['before_pct']}% -> {rel['after_pct']}%\n"
            )
            self.calc_box.delete("1.0", tk.END)
            self.calc_box.insert(tk.END, text)
            self.tabs.select(0)
            self.status.set("Calculation complete.")
        except Exception as exc:
            messagebox.showerror("Calculation Error", str(exc))

    def start_simulation(self):
        try:
            p = self._params()
        except Exception as exc:
            messagebox.showerror("Input Error", str(exc))
            return

        self.btn_sim.config(state=tk.DISABLED)
        self.btn_calc.config(state=tk.DISABLED)
        self.progress.start(10)
        self.tabs.select(1)
        self.status.set("Simulating...")
        threading.Thread(target=self._sim_worker, args=(p,), daemon=True).start()

    def _sim_worker(self, p: dict):
        try:
            svc = raid_calculations.service_time_ms(p["seek_ms"], p["rpm"], p["block_kb"] * 1024, p["transfer_MBps"])
            blocks = [f"iot_block_{i:04d}".encode().ljust(128, b".") for i in range(p["blocks"])]
            strip_map = raid_simulation.strip_data_to_disks(blocks, p["num_disks"], p["block_kb"], p["raid_level"])
            self.last_strip_map = strip_map

            res = raid_simulation.run_simulation(
                p["num_disks"],
                strip_map,
                svc,
                p["block_kb"],
                simulate_parity=p["raid_level"] in ("RAID 5", "RAID 6"),
                log_cb=self._enqueue_log,
            )
            rel = raid_calculations.compute_iot_reliability(self.raw_df, p["raid_level"]) if self.raw_df is not None else {"before_pct": 100.0, "after_pct": 99.0}
            load = raid_calculations.disk_load(p["total_iops"], p["read_pct"] / 100.0, p["write_pct"] / 100.0, p["raid_level"])
            usable = raid_calculations.usable_capacity_gb(p["num_disks"], p["disk_size_gb"], p["raid_level"])

            self.run_id += 1
            row = {
                "RunID": self.run_id,
                "RAID": p["raid_level"],
                "NumDisks": p["num_disks"],
                "BlockSizeKB": p["block_kb"],
                "TotalBlocks": res["TotalBlocks"],
                "TotalTime_s": res["TotalTime_s"],
                "IOPS_effective": res["IOPS_effective"],
                "Throughput_MBps": res["Throughput_MBps"],
                "UsableCapacity_GB": round(usable, 2),
                "DiskLoad_IOPS": round(load, 2),
                "ReliabilityBefore_pct": rel["before_pct"],
                "ReliabilityAfter_pct": rel["after_pct"],
            }
            self.report_df = data_analysis.append_run(self.report_df, row)
            self.run_history.append(row)
            self.root.after(0, lambda: self._on_sim_done(res))
        except Exception as exc:
            self.root.after(0, lambda: (self._reset_buttons(), messagebox.showerror("Simulation Error", str(exc))))

    def _on_sim_done(self, res: dict):
        self._reset_buttons()
        self.data_box.delete("1.0", tk.END)
        self.data_box.insert(tk.END, self.report_df.to_string(index=False))
        self._render_charts()
        self.status.set(f"Done in {res['TotalTime_s']}s (IOPS={res['IOPS_effective']})")

    def _reset_buttons(self):
        self.progress.stop()
        self.btn_sim.config(state=tk.NORMAL)
        self.btn_calc.config(state=tk.NORMAL)

    def _render_charts(self):
        for w in self.graph_tab.winfo_children():
            w.destroy()
        fig = visualization.plot_iot_dual(self.report_df)
        canvas = FigureCanvasTkAgg(fig, master=self.graph_tab)
        canvas.draw()
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

    def rebuild_disk(self):
        if not self.last_strip_map:
            messagebox.showwarning("Warning", "Run a simulation first.")
            return
        if self.raid_var.get() == "RAID 0":
            messagebox.showwarning("RAID 0", "RAID 0 has no parity or mirror for rebuild.")
            return
        self.tabs.select(1)
        res = raid_simulation.simulate_rebuild(0, self.last_strip_map, 5.0, log_cb=self._enqueue_log)
        messagebox.showinfo("Rebuild Result", f"Success: {res['success']}\nBlocks: {res['matched_blocks']}/{res['rebuilt_blocks']}\nTime: {res['rebuild_time_s']}s")

    def export_report(self):
        if self.report_df.empty:
            messagebox.showwarning("Warning", "No runs to export.")
            return
        try:
            p = self._params()
            out_dir = "reports"
            os.makedirs(out_dir, exist_ok=True)
            data_analysis.save_report_csv(self.report_df, os.path.join(out_dir, "RAID_Report.csv"))
            visualization.plot_iot_dual(self.report_df, save_path=os.path.join(out_dir, "plot_1_iot_dual.png"))
            visualization.plot_capacity_breakdown(p["num_disks"], p["disk_size_gb"], p["raid_level"], save_path=os.path.join(out_dir, "plot_2_capacity.png"))
            visualization.plot_time_vs_size(self.run_history, save_path=os.path.join(out_dir, "plot_3_time_vs_size.png"))

            with open(os.path.join(out_dir, "config.json"), "w", encoding="utf-8") as f:
                json.dump(p, f, indent=2)

            stats = data_analysis.summary_statistics(self.report_df)
            with open(os.path.join(out_dir, "Summary.txt"), "w", encoding="utf-8") as f:
                f.write(self.calc_box.get("1.0", tk.END) + "\n")
                f.write("Summary Statistics:\n" + json.dumps(stats, indent=2))

            messagebox.showinfo("Exported", "Saved RAID_Report.csv, Summary.txt, config.json, and PNG plots to reports/.")
        except Exception as exc:
            messagebox.showerror("Export Error", str(exc))

    def save_log(self):
        path = filedialog.asksaveasfilename(defaultextension=".txt", filetypes=[("Text", "*.txt")])
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.log_box.get("1.0", tk.END))
            self.status.set("Log saved.")

    def reset(self):
        self.report_df = data_analysis.create_report_df()
        self.run_history.clear()
        self.run_id = 0
        self.calc_box.delete("1.0", tk.END)
        self.log_box.delete("1.0", tk.END)
        self.data_box.delete("1.0", tk.END)
        self.status.set("Reset complete.")

    def show_help(self):
        msg = (
            "Formulas:\n"
            "- Rotational Latency = (60 / RPM) * 1000 / 2\n"
            "- Service Time = Seek + Rotational Latency + Transfer Time\n"
            "- Disk Load = Total_IOPS*Read% + Total_IOPS*Write%*Write_Penalty\n"
            "- Idea 3: NumPy mean interpolation fills NaNs; RAID 1/6 boost reliability."
        )
        messagebox.showinfo("Help & Formulas", msg)


if __name__ == "__main__":
    root = tk.Tk()
    RaidApp(root)
    root.mainloop()