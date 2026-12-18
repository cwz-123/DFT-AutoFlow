"""Linux Slurm 单链工作流。默认预检，显式 --apply 才提交。"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
import xml.etree.ElementTree as ET

from audit import manifest, scan


def require(condition, why):
    if not condition:
        raise ValueError(why)


def command(folder, *args):
    return subprocess.run(args, cwd=folder, capture_output=True, text=True,
                          timeout=60, check=True).stdout.strip()


def structure(path):
    rows = path.read_text().splitlines()
    require(float(rows[1]) == 1 and rows[7].lower().startswith("d"),
            "仅支持比例 1、含元素行、无约束 Direct 坐标")
    symbols = rows[5].split()
    counts = list(map(int, rows[6].split()))
    require(len(symbols) == len(counts) and min(counts) > 0, "元素计数异常")
    n = sum(counts)
    xyz = [list(map(float, row.split()[:3])) for row in rows[2:5]+rows[8:8+n]]
    require(len(xyz) == n+3 and all(len(v) == 3 and all(map(math.isfinite, v))
                                    for v in xyz), "坐标不完整")
    return (symbols, counts), xyz[:3], xyz[3:]


def params(folder):
    tags = {}
    for line in (folder/"INCAR").read_text().splitlines():
        line = re.split(r"[!#]", line)[0].strip()
        if not line:
            continue
        k, v = line.split("=", 1)
        k = k.strip().upper()
        require(k not in tags and ";" not in v, "INCAR 每行一个键且不重复")
        tags[k] = v.strip()
    require(tags.get("ISTART", "0") == "0" and tags.get("ICHARG", "2") == "2"
            and not ({"IMAGES", "LHFCALC", "LDAU", "KPAR_OPT"} & tags.keys()),
            "仅支持常规从头自洽，复杂任务请单独复核")
    return tags


def inspect_run(folder, kind, force, state, code):
    if state == "NODE_FAIL":
        return "retry"
    if state != "TIMEOUT" and (state, code) != ("COMPLETED", "0:0"):
        return "review"
    out = (folder/"OUTCAR").read_text(errors="replace")
    if any(k in out for k in ("VERY BAD NEWS", "BRMIX: very serious", "ZBRENT: fatal", "STOPCAR:")):
        return "review"
    marker = "aborting loop because EDIFF is reached"
    if state == "COMPLETED" and "General timing and accounting" not in out:
        return "review"
    frames = []
    try:
        for _, node in ET.iterparse(folder/"vasprun.xml"):
            if node.tag == "calculation":
                frames.append(node)
    except ET.ParseError as exc:
        if state != "TIMEOUT" or exc.code not in (3, 5, 6):
            raise
    if not frames:
        return "review"
    tags = params(folder)
    steps = [len(f.findall("scstep")) for f in frames]
    cap = int(tags.get("NELM", 60))
    if min(steps) < 1:
        return "review"
    if max(steps) >= cap:
        if state == "COMPLETED" and cap < 160 and out.count(marker) < len(frames):
            return "nelm"
        return "review"
    if out.count(marker) != len(frames):
        return "review"
    for f in frames:
        require(math.isfinite(float(f.findtext("./energy/i[@name='e_fr_energy']", "nan"))),
                "缺少有限总能")
    if kind == "static":
        return "done" if len(frames) == 1 and state == "COMPLETED" else "review"
    ids, lattice, initial = structure(folder/"POSCAR")
    ids2, lattice2, final = structure(folder/"CONTCAR")
    require(ids == ids2 and all(math.dist(a,b)<1e-7 for a,b in zip(lattice,lattice2)), "晶格或元素变化")
    def matrix(key):
        values = [list(map(float, row.text.split())) for row in
                  frames[-1].findall(key + "/v")]
        require(all(len(v) == 3 and all(map(math.isfinite, v)) for v in values),
                "XML 向量异常")
        return values
    pos = matrix("./structure/varray[@name='positions']")
    forces = matrix("./varray[@name='forces']")
    require(len(initial) == len(pos) == len(forces), "XML 原子数异常")
    require(all(abs(x-y-round(x-y)) < 2e-6 for p,q in zip(pos,final)
                for x,y in zip(p,q)), "CONTCAR 与末个完整计算帧不符")
    if state == "TIMEOUT":
        return "resume"
    r = scan(folder, state, force, code)
    print(json.dumps(r, ensure_ascii=False), flush=True)
    if r["frames"] != len(frames) or r.get("atoms") != len(initial):
        return "review"
    if abs(max(math.hypot(*v) for v in forces)-r["fmax_eV_A"]) > 2e-5:
        return "review"
    if r["decision"] == "CHECK_STRUCTURE" and max(math.hypot(*v) for v in forces) < force:
        return "done"
    if len(frames) == int(tags["NSW"]) and "reached required accuracy" not in out:
        return "resume"
    return "review"


def prepare(src, dst, parent, action):
    dst.mkdir()
    for name in manifest(src):
        shutil.copyfile(src/name, dst/name)
    if parent:
        shutil.copyfile(parent/"CONTCAR", dst/"POSCAR")
    if action == "nelm":
        path = dst/"INCAR"
        limit = min(160, 2*int(params(dst).get("NELM", 60)))
        text = re.sub(r"(?im)^[ \t]*NELM[ \t]*=.*$", "", path.read_text())
        path.write_text(text + f"\nNELM = {limit}\n")


def tick(root, cfg, db, save, call=command):
    history = db["jobs"]
    i = db["index"]
    if i == len(cfg["tasks"]):
        return "完成"
    task = cfg["tasks"][i]
    prev = history[-1] if history else None
    src = root/task["dir"]
    parent = None
    action = "start"
    if prev:
        folder = root/prev["path"]
        require(prev.get("phase") == "released", "提交或释放状态不明，请人工查账")
        require(manifest(folder) == prev["hash"], "运行输入已变更")
        if prev["index"] == i:
            jid = prev["id"]
            queue = call(folder, "squeue", "-h", "--me", "-o", "%i %T")
            active = next((row.split()[1] for row in queue.splitlines()
                           if row.split() and row.split()[0] == jid), "")
            if active:
                return f"{jid} {active}"
            rows = call(folder, "sacct", "-X", "-nP", "-j", jid,
                        "-o", "JobIDRaw,State,ExitCode,WorkDir").splitlines()
            if not rows:
                return f"{jid} 等待记账"
            fields = rows[0].split("|")
            require(len(rows) == 1 and len(fields) == 4 and fields[0] == jid
                    and Path(fields[3]).resolve() == folder, "作业号或目录不匹配")
            state, code = fields[1:3]
            if state in {"PENDING","RUNNING","COMPLETING","CONFIGURING","REQUEUED"}:
                return f"{jid} {state}"
            action = inspect_run(folder, task["kind"], task.get("force"), state, code)
            prev.update(state=state, code=code, decision=action)
            save()
            require(action != "review", "异常需人工复核")
            if action == "done":
                if task["kind"] == "relax":
                    prev["final"] = hashlib.sha256((folder/"CONTCAR").read_bytes()).hexdigest()
                db["index"] += 1
                save()
                return tick(root, cfg, db, save, call)
            require(sum(j["index"] == i for j in history) <= cfg["retries"], "重试已达上限")
            src = folder
            parent = folder if action == "resume" else None
        elif task.get("inherit"):
            require(prev.get("final") == hashlib.sha256((folder/"CONTCAR").read_bytes()).hexdigest(),
                    "父结构已变化")
            parent = folder
    cost = cfg["cores"] * cfg["minutes"] / 60
    require((len(history)+1)*cost <= cfg["budget"], "全时限预留将超预算")
    if (root/"PAUSE").exists():
        return "暂停"
    dst = root/"runs"/f"{len(history)+1:04d}"
    prepare(src, dst, parent, action)
    record = dict(index=i, path=str(dst.relative_to(root)), hash=manifest(dst),
                  phase="intent", action=action)
    history.append(record)
    save()
    jid = call(dst, "sbatch", "--hold", "--parsable", "--nodes=1",
               "--ntasks="+str(cfg["cores"]), "--cpus-per-task=1",
               "--time="+str(cfg["minutes"]), "run.sh").split(";")[0]
    require(re.fullmatch("[0-9]+", jid) and all(j.get("id") != jid for j in history[:-1]),
            "作业号未知或重复")
    record.update(id=jid, phase="held")
    save()
    info = call(dst, "scontrol", "show", "job", "-o", jid).split()
    duration = next(x.split("=")[1] for x in info if x.startswith("TimeLimit="))
    parts = list(map(int, duration.replace("-", ":").split(":")))
    require(len(parts) in (3,4) and sum(x*y for x,y in zip(reversed(parts),
            [1,60,3600,86400])) == 60*cfg["minutes"], "挂起时限不符")
    require(all(x in info for x in ("JobId="+jid, "WorkDir="+str(dst),
            "JobState=PENDING", "NumCPUs="+str(cfg["cores"]))) and manifest(dst) == record["hash"],
            "挂起作业资源或输入不符")
    require(not (root/"PAUSE").exists(), "暂停，作业保持挂起")
    call(dst, "scontrol", "release", jid)
    record["phase"] = "released"
    save()
    return f"{jid} 已释放 {action} {task['dir']}"


def main():

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("plan", type=Path)
    p.add_argument("--apply", action="store_true")
    p.add_argument("--once", action="store_true")
    args = p.parse_args()
    root = args.plan.resolve().parent
    cfg = json.loads(args.plan.read_text(encoding="utf-8-sig"))
    require(all(type(cfg[k]) is int and cfg[k] > 0 for k in
                ("cores", "minutes", "budget", "interval")) and
            type(cfg["retries"]) is int and 0 <= cfg["retries"] <= 3, "资源参数错误")
    require(cfg["tasks"], "空任务")
    hashes = []
    for i, task in enumerate(cfg["tasks"]):
        src = (root/task["dir"]).resolve()
        require(src.parent == root and src.name == task["dir"] and src.name != "runs", "模板须为项目直接子目录")
        hashes.append(manifest(src))
        tags = params(src)
        ids = structure(src/"POSCAR")[0]
        if task.get("inherit"):
            require(i and cfg["tasks"][i-1]["kind"] == "relax" and ids == last_ids
                    and hashes[i]["POTCAR"] == hashes[i-1]["POTCAR"], "继承条件不符")
        last_ids = ids
        if task["kind"] == "relax":
            require(tags.get("IBRION") in ("1","2") and tags.get("ISIF") == "2"
                    and int(tags["NSW"]) > 0 and 0 < task["force"] < math.inf
                    and float(tags["EDIFFG"]) == -task["force"], "弛豫参数不符")
        else:
            require(task["kind"] == "static" and tags.get("NSW") == "0", "需要 NSW=0")
    print("模板检查通过，单次预留核时", cfg["cores"]*cfg["minutes"]/60, flush=True)
    if not args.apply:
        return
    import fcntl
    signature = hashlib.sha256(json.dumps([cfg, hashes], sort_keys=True).encode()).hexdigest()
    with (root/".flow.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        path = root/"flow-state.json"
        db = json.loads(path.read_text()) if path.exists() else dict(signature=signature,index=0,jobs=[])
        require(db["signature"] == signature, "计划或模板变化，停止")
        require(not (root/"runs").is_symlink(), "拒绝链接目录")
        (root/"runs").mkdir(exist_ok=True)
        def save():
            tmp = path.with_suffix(".tmp")
            with tmp.open("w") as f:
                json.dump(db, f, indent=2)
                f.flush()
                os.fsync(f.fileno())
            tmp.replace(path)
        while not (root/"PAUSE").exists():
            require(all(manifest(root[t["dir"]]) == h for t,h in zip(cfg["tasks"],hashes)),
                    "模板已变更")
            message = tick(root, cfg, db, save)
            print(time.strftime("%F %T"), message, flush=True)
            if args.once or message == "完成":
                return
            time.sleep(cfg["interval"])


if __name__ == "__main__":
    main()
