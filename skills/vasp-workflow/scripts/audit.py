"""只读检查常规 VASP 弛豫。仅做初筛，不替代物性验收。"""
import argparse
import hashlib
import json
import math
import re
from pathlib import Path


def scan(folder, state, limit, exit_code):
    if not math.isfinite(limit) or limit <= 0:
        raise ValueError("力阈值必须为有限正数")
    result = dict(state=state, threshold=limit, frames=0, decision="REVIEW")
    if state in {"RUNNING", "PENDING", "COMPLETING", "CONFIGURING", "SUSPENDED"}:
        return dict(result, decision="WAIT")
    if state != "COMPLETED" or exit_code != "0:0":
        return dict(result, reason="核实调度记录和退出码，禁止自动放行")
    n = None
    scf = marker = footer = False
    problems = []
    forces = []
    with (folder / "OUTCAR").open(errors="replace", encoding="utf8") as stream:
        for line in stream:
            hit = re.search(r"\bNIONS\s*=\s*(\d+)", line)
            if hit:
                if n is not None and forces:
                    problems.append("疑似拼接输出")
                n = int(hit[1])
            if "Iteration" in line and re.search(r"\(\s*\d+\)", line):
                scf = marker = footer = False
            if "aborting loop because EDIFF is reached" in line:
                scf = True
            if "TOTAL-FORCE" in line and "POSITION" in line:
                if not n or not next(stream, "").strip().startswith("---"):
                    return dict(result, reason="缺失原子数或力表标题异常")
                if not scf:
                    problems.append(f"第{len(forces)+1}帧缺电子收敛标志")
                scf = marker = footer = False
                norms = []
                for _ in range(n):
                    values = list(map(float, next(stream, "").split()))
                    if len(values) != 6 or not all(map(math.isfinite, values)):
                        return dict(result, reason="力表截断或非有限值")
                    norms.append(math.hypot(*values[3:]))
                forces.append(max(norms))
                result.update(frames=len(forces), atoms=n, fmax_eV_A=forces[-1],
                              atom_1based=norms.index(forces[-1])+1)
            if "reached required accuracy" in line:
                marker = True
            if "General timing and accounting" in line:
                footer = True
            if any(x in line for x in ("BRMIX: very serious", "ZBRENT: fatal", "VERY BAD NEWS", "STOPCAR:")):
                problems.append(line.strip()[:80])
    if not forces or forces[-1] >= limit:
        problems.append("末帧缺失或最大力未低于目标")
    if not (marker and footer) or scf:
        problems.append("核实末轮离子收敛及正常结束标志")
    if not (folder / "CONTCAR").is_file() or not (folder / "CONTCAR").stat().st_size:
        problems.append("缺末态结构")
    return dict(result, recent_fmax=forces[-5:], issues=problems,
                decision="REVIEW" if problems else "CHECK_STRUCTURE")


def manifest(folder):
    hashes = {}
    for name in ("POSCAR", "INCAR", "POTCAR", "KPOINTS", "run.sh"):
        path = folder / name
        if not path.is_file() or not path.stat().st_size:
            raise ValueError("缺少或空文件 " + name)
        hashes[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["hash", "relax"])
    p.add_argument("folder", type=Path)
    p.add_argument("--state", default="UNKNOWN")
    p.add_argument("--exit-code", default="")
    p.add_argument("--force", type=float)
    a = p.parse_args()
    try:
        if a.mode == "hash":
            report = manifest(a.folder)
        else:
            if a.force is None:
                p.error("需要 --force，单位 eV/Å")
            report = scan(a.folder, a.state, a.force, a.exit_code)
    except (OSError, ValueError) as err:
        p.error(str(err))
    print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
    if a.mode == "relax" and report["decision"] != "CHECK_STRUCTURE":
        raise SystemExit(1)
