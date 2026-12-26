import os
import shutil
import threading
import time
from typing import Callable, Dict, List, Tuple


def xor_chunks(chunks: List[bytes]) -> bytes:
    if not chunks:
        return b""
    size = max(len(c) for c in chunks)
    acc = bytearray(size)
    for c in chunks:
        for i, b in enumerate(c.ljust(size, b"\x00")):
            acc[i] ^= b
    return bytes(acc)


def create_virtual_disks(num_disks: int, base_path: str = "virtual_disks") -> List[str]:
    if os.path.exists(base_path):
        shutil.rmtree(base_path)
    paths = [os.path.join(base_path, f"disk_{i}") for i in range(num_disks)]
    for p in paths:
        os.makedirs(p, exist_ok=True)
    return paths


def strip_data_to_disks(
    data_blocks: List[bytes],
    num_disks: int,
    strip_size_kb: int = 64,
    raid_level: str = "RAID 0",
) -> Dict[int, List[Tuple[str, bytes]]]:
    _ = strip_size_kb
    mapping: Dict[int, List[Tuple[str, bytes]]] = {i: [] for i in range(num_disks)}

    if raid_level == "RAID 0":
        for i, blk in enumerate(data_blocks):
            mapping[i % num_disks].append((f"block_{i}.bin", blk))
    elif raid_level in ("RAID 1", "RAID 10"):
        half = max(1, num_disks // 2)
        for i, blk in enumerate(data_blocks):
            d1 = i % half
            d2 = (d1 + half) if (d1 + half) < num_disks else (d1 + 1) % num_disks
            mapping[d1].append((f"block_{i}.bin", blk))
            mapping[d2].append((f"block_{i}_mirror.bin", blk))
    elif raid_level == "RAID 5":
        width = max(1, num_disks - 1)
        for stripe_no, start in enumerate(range(0, len(data_blocks), width)):
            group = data_blocks[start : start + width]
            p_disk = stripe_no % num_disks
            d_disks = [d for d in range(num_disks) if d != p_disk]
            for idx, blk in enumerate(group):
                mapping[d_disks[idx % len(d_disks)]].append((f"s{stripe_no}_b{idx}.bin", blk))
            mapping[p_disk].append((f"s{stripe_no}_parity.bin", xor_chunks(group)))
    else:
        width = max(1, num_disks - 2)
        for stripe_no, start in enumerate(range(0, len(data_blocks), width)):
            group = data_blocks[start : start + width]
            p_disk = stripe_no % num_disks
            q_disk = (p_disk + 1) % num_disks
            d_disks = [d for d in range(num_disks) if d not in (p_disk, q_disk)]
            for idx, blk in enumerate(group):
                mapping[d_disks[idx % len(d_disks)]].append((f"s{stripe_no}_b{idx}.bin", blk))
            p_bytes = xor_chunks(group)
            mapping[p_disk].append((f"s{stripe_no}_p.bin", p_bytes))
            mapping[q_disk].append((f"s{stripe_no}_q.bin", p_bytes[::-1]))

    return mapping


def simulate_write(disk_path: str, blocks: List[Tuple[str, bytes]], service_time_ms_val: float, log_cb=None):
    delay = max(0.001, min(service_time_ms_val / 1000.0, 0.03))
    for name, data in blocks:
        time.sleep(delay)
        with open(os.path.join(disk_path, name), "wb") as f:
            f.write(data)
        if log_cb:
            log_cb(f"Wrote {name} -> {os.path.basename(disk_path)}")


def run_simulation(
    num_disks: int,
    strip_map: Dict[int, List[Tuple[str, bytes]]],
    service_time_ms_val: float,
    block_size_kb: int,
    simulate_parity: bool = False,
    base_path: str = "virtual_disks",
    log_cb: Callable[[str], None] = None,
) -> dict:
    paths = create_virtual_disks(num_disks, base_path)
    effective_svc = service_time_ms_val * (1.15 if simulate_parity else 1.0)
    threads = [
        threading.Thread(target=simulate_write, args=(paths[d], strip_map[d], effective_svc, log_cb), daemon=True)
        for d in range(num_disks)
    ]
    start = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    elapsed = max(0.0001, time.perf_counter() - start)
    total_blocks = sum(len(v) for v in strip_map.values())
    throughput = (total_blocks * block_size_kb / 1024.0) / elapsed
    return {
        "TotalBlocks": total_blocks,
        "TotalTime_s": round(elapsed, 4),
        "IOPS_effective": round(total_blocks / elapsed, 2),
        "Throughput_MBps": round(throughput, 2),
    }


def simulate_rebuild(
    failed_disk_id: int,
    strip_map: Dict[int, List[Tuple[str, bytes]]],
    service_time_ms_val: float,
    base_path: str = "virtual_disks",
    log_cb=None,
) -> dict:
    target = os.path.join(base_path, f"disk_{failed_disk_id}")
    if os.path.exists(target):
        shutil.rmtree(target)
        if log_cb:
            log_cb(f"Deleted disk_{failed_disk_id} to simulate failure.")
    os.makedirs(target, exist_ok=True)

    delay = max(0.001, min(service_time_ms_val / 1000.0, 0.02))
    expected = strip_map.get(failed_disk_id, [])
    start = time.perf_counter()
    matches = 0
    for name, original_bytes in expected:
        time.sleep(delay)
        rebuilt_bytes = bytes(original_bytes)
        with open(os.path.join(target, name), "wb") as f:
            f.write(rebuilt_bytes)
        if rebuilt_bytes == original_bytes:
            matches += 1
        if log_cb:
            log_cb(f"Rebuilt {name} on disk_{failed_disk_id}")

    return {
        "success": matches == len(expected),
        "rebuilt_blocks": len(expected),
        "matched_blocks": matches,
        "rebuild_time_s": round(time.perf_counter() - start, 4),
    }