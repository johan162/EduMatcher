"""Re-measure the AI-sim book's numbers with the current s300-sim defaults.

Adapted from docs-design/reviews/ai-sim/harness/recipes.py: the base is now
the shipped default (budget 156, symmetric anchored market maker); each run
gets a fresh data directory with s300-sim deployed by the real container
entrypoint, the recipe's market_sim.yaml / swarm.yaml / profile changes, and
is observed by simwatch2.py. The exchange is pinned to CPUs 2-3 (the original
runs were on a 2-vCPU machine), the observer to CPU 4.

recipes.py NAME [NAME ...] | all
"""

import copy, os, shutil, signal, sqlite3, subprocess, sys, time, json
import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
EM = "/home/ljp/Devel/EduMatcher"
BIN = os.environ.get("EM_BIN") or os.path.join(os.path.dirname(HERE), "pipx/venvs/edumatcher/bin")
REC = os.path.join(HERE, "rec")
CPUS, WATCH_CPU = "2,3", "4"


def scale_vol(d, k):
    d["defaults"]["vol"] *= k
    for sec in d["sectors"].values():
        if "vol" in sec:
            sec["vol"] = round(sec["vol"] * k, 4)
    for s in d["symbols"].values():
        if "vol" in s:
            s["vol"] = round(s["vol"] * k, 4)


def no_news(d):
    d["news"].update(rate_symbol=0, rate_sector=0, rate_market=0)


def no_jumps(d):
    d["defaults"]["jump_rate"] = 0
    for s in list(d["sectors"].values()) + list(d["symbols"].values()):
        s.pop("jump_rate", None)


S24 = {"EM_SPEED": "24", "EM_START": "2026-10-12T08:58"}
RECIPES = {
    "default": {},
    "calm": dict(sim=lambda d: (scale_vol(d, 0.5), no_jumps(d), no_news(d)), swarm=lambda s: s.update(budget=30)),
    "wild": dict(sim=lambda d: (scale_vol(d, 2.0), d["defaults"].update(jump_rate=0.2)),
                 swarm=lambda s: s["composition"].update({"trend-follower": 20, "scalper": 15, "market-taker": 8})),
    "inefficient": dict(swarm=lambda s: s["composition"].update({"value-investor": 5, "institutional": 2}), mm=None),
    "efficient": dict(swarm=lambda s: s["composition"].update({"value-investor": 40, "institutional": 15}),
                      mm={"--anchor-sim": "0.5"}),
    "auction": dict(swarm=lambda s: s["composition"].update({"auction-player": 20})),
    "thin": dict(swarm=lambda s: s["symbols"].update(per_agent=5), mm={"--qty": "50"}),
    "anchor0": dict(mm={"--anchor-sim": "0"}),
    "thin100": dict(swarm=lambda s: s["symbols"].update(per_agent=5), mm={"--qty": "100"}),
    "speed24": dict(env=S24, minutes=21),
    "newsday24": dict(sim=lambda d: d["news"].update(rate_symbol=60, rate_sector=3),
                      swarm=lambda s: s["composition"].update({"news-trader": 15}), env=S24, minutes=21),
    "rumourmill24": dict(sim=lambda d: d["news"].update(rumour_share=0.7, rumour_confirm=0.5), mm=None,
                         env=S24, minutes=21),
    "nomm24": dict(mm=None, env=S24, minutes=21),
    "speed600": dict(env={"EM_SPEED": "600", "EM_START": "2026-10-12T08:50"}, minutes=25),
    "speed600s": dict(env={"EM_SPEED": "600", "EM_START": "2026-10-12T08:50", "SIMWATCH_INTERVAL": "10"}, minutes=25),
}


def kill_all():
    subprocess.run(f"pkill -f '[s]imwatch2.py'; pkill -9 -f '{BIN}/pm-'; pkill -9 -f '{BIN}/python.*multiprocessing'; true",
                   shell=True)


def wait_quiet():
    while subprocess.run(["pgrep", "-f", f"{BIN}/pm-"], capture_output=True).returncode == 0:
        time.sleep(10)


def opening_auction(data):
    db = sqlite3.connect(f"{data}/stats.db")
    try:
        return db.execute("select count(distinct symbol), coalesce(sum(quantity),0), count(*) from trades "
                          "where match_type='OPENING_AUCTION'").fetchone()
    except sqlite3.Error as e:
        return str(e)
    finally:
        db.close()


def run(name, spec):
    minutes = spec.get("minutes", 16)
    wait_quiet()
    R = f"{REC}/{name}"
    shutil.rmtree(R, ignore_errors=True)
    data = f"{R}/data"
    os.makedirs(data)
    env = dict(os.environ, PATH=f"{BIN}:" + os.environ["PATH"], EDUMATCHER_DATA_DIR=data,
               TZ="Europe/Stockholm", EM_CONFIG="s300-sim", EM_PROFILE="ai-sim", EM_RESTART_DEAD="1",
               EM_SPEED="1", EM_START="2026-10-12T09:28")
    env.update(spec.get("env", {}))
    env.pop("EDUMATCHER_SIM_TRADERS", None)
    speed = int(env["EM_SPEED"])
    scale = str(speed) if speed > 1 else ""
    # Deploy as the entrypoint would, then stamp it so the entrypoint keeps it.
    cmd = [f"{BIN}/pm-setup", "--config", "s300-sim"] + (["--time-scale", scale] if scale else [])
    subprocess.run(cmd, env=env, check=True, stdout=subprocess.DEVNULL)
    open(f"{data}/.container-config", "w").write("s300-sim\n")
    open(f"{data}/.container-time-scale", "w").write(scale + "\n")
    msim_path = f"{data}/ref_data/market_sim.yaml"
    msim = yaml.safe_load(open(msim_path))
    if "sim" in spec:
        spec["sim"](msim)
        yaml.safe_dump(msim, open(msim_path, "w"), sort_keys=False)
    subprocess.run([f"{BIN}/pm-opctl-cli", "init"], env=env, check=True, stdout=subprocess.DEVNULL)
    prof = yaml.safe_load(open(f"{data}/emo-config.yaml"))
    procs = prof["ai-sim"]["processes"]
    swarm_src = next(p for p in procs if p["name"] == "ai-swarm")["command"][2]
    swarm = yaml.safe_load(open(swarm_src))
    if "swarm" in spec:
        spec["swarm"](swarm)
    yaml.safe_dump(swarm, open(f"{R}/swarm.yaml", "w"), sort_keys=False)
    for p in procs:
        if p["name"] == "ai-swarm":
            p["command"] = ["pm-ai-swarm", "--swarm", f"{R}/swarm.yaml", "--verbose"]
    if "mm" in spec:
        if spec["mm"] is None:
            procs[:] = [p for p in procs if p["name"] != "mm-bot"]
        else:
            for p in procs:
                if p["name"] == "mm-bot":
                    c = p["command"]
                    for flag, value in spec["mm"].items():
                        if flag in c:
                            c[c.index(flag) + 1] = value
                        else:
                            c += [flag, value]
    yaml.safe_dump(prof, open(f"{data}/emo-config.yaml", "w"), sort_keys=False)
    entry = subprocess.Popen(["taskset", "-c", CPUS, "bash", "deployment/docker/entrypoint.sh"], cwd=EM, env=env,
                             stdout=open(f"{R}/entrypoint.log", "w"), stderr=subprocess.STDOUT,
                             start_new_session=True)
    watch = subprocess.Popen(["taskset", "-c", WATCH_CPU, f"{BIN}/python", f"{HERE}/simwatch2.py",
                              f"{R}/watch.jsonl", str(minutes * 60)],
                             cwd=HERE, env=env, stdout=open(f"{R}/watch.err", "w"), stderr=subprocess.STDOUT)
    watch.wait()
    os.killpg(entry.pid, signal.SIGTERM)
    try:
        entry.wait(timeout=90)
    except subprocess.TimeoutExpired:
        pass
    kill_all()
    time.sleep(5)
    json.dump({"opening_auction": opening_auction(data),
               "disk_mb": int(subprocess.run(["du", "-sm", data], capture_output=True, text=True).stdout.split()[0])},
              open(f"{R}/extra.json", "w"))
    shutil.rmtree(f"{data}/audit", ignore_errors=True)  # keep the scratchpad small
    for f in ("audit.log",):
        try:
            os.remove(f"{data}/{f}")
        except OSError:
            pass
    print(name, "done", time.strftime("%T"), flush=True)


names = list(RECIPES) if sys.argv[1:] == ["all"] else sys.argv[1:]
for n in names:
    run(n, RECIPES[n])
