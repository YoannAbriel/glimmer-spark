"""Fixed temperature-zero evaluation. Only visible responses are archived."""

import argparse
import fcntl
import hashlib
import json
import re
import signal
import subprocess
import sys
import time

import bench

PY = """Réponds uniquement par du code Python exécutable, sans balises, sans tests ni explication. Bibliothèque standard autorisée. """
SOURCE = '''"""Render queue. Preserve this module's public API and formatting."""


class Queue:
    def __init__(self):
        self._jobs = {}
        self._serial = 0

    def submit(self, key, priority, payload):
        """New jobs get a sequence number. Updates keep their original number."""
        self._serial += 1
        self._jobs[key] = (priority, self._serial, payload)

    def cancel(self, key):
        """Return True exactly when the job was present."""
        return self._jobs.pop(key, None) is not None

    def take(self):
        """Highest priority first, then earliest submission. None if empty."""
        if not self._jobs:
            return None
        key = max(self._jobs, key=lambda k: self._jobs[k])
        _, _, payload = self._jobs.pop(key)
        return key, payload

    def __len__(self):
        return len(self._jobs)
'''
PROMPTS = {
    "queue": PY
    + """Corrige ce module de file de rendu et renvoie le fichier entier. Ne modifie que le corps de submit et de take, conserve toutes les autres lignes à l'identique, y compris les docstrings. Les clés sont hachables, les payloads ne sont pas comparables. Priorités entières. Une mise à jour change priorité et payload tout en préservant l'ancienneté. Une réinsertion après annulation est une nouvelle soumission. Ne crée aucun attribut supplémentaire.

"""
    + SOURCE,
    "slots": PY
    + """Implémente free_slots(busy, start, end, duration). Les créneaux occupés sont des couples d'entiers [a,b) éventuellement désordonnés, imbriqués, adjacents ou hors fenêtre. busy peut être un générateur à parcours unique. Ignore les couples où b <= a. Renvoie la liste triée de tous les intervalles libres MAXIMAUX sous forme de tuples dans [start,end) dont la longueur est au moins duration. Si duration <= 0, lève ValueError même si la fenêtre est vide. Si end <= start et duration > 0, renvoie []. Ne modifie jamais la liste source. O(n log n) au pire, aucune itération minute par minute.""",
    "cache": PY
    + """Écris une classe Cache(capacity) LRU avec TTL. capacity est un entier positif ou nul. put(key, value, now, ttl) enregistre ou remplace la valeur et l'échéance now+ttl et rend la clé la plus récente. Si ttl <= 0, supprime la clé sans en évincer une autre. get(key, now) renvoie la valeur ou None, et rend une clé trouvée la plus récente sans prolonger son TTL. Les appels ont un temps entier non décroissant. Une clé est expirée dès now >= échéance. À chaque insertion, élimine les entrées expirées avant toute éviction LRU. Zéro capacité est valide. Clés hachables non comparables. get et put en O(log n) amorti ou mieux. La mémoire doit rester en O(capacity + 1) même après un million de mises à jour de la même clé avec un TTL très long. N'utilise pas l'horloge système.""",
    "plan": PY
    + """Implémente plan(jobs) pour un GPU unique. jobs est une liste de tuples (start,end,score) d'entiers avec start < end. Chaque tâche occupe [start,end). On peut choisir zéro tâche. Renvoie (score_total, indices) avec le score maximal sans chevauchement et la liste des indices d'origine retenus dans l'ordre chronologique. À score égal, choisis le moins de tâches puis la liste d'indices lexicographiquement la plus petite. Les scores négatifs et les doublons sont permis. Ne modifie pas jobs. Solution polynomiale obligatoire, n <= 400.""",
    "stats": """Retourne uniquement un objet JSON valide sans balise. À partir des lignes (id, tentative, statut, durée_ms) ci-dessous, garde par id la tentative au numéro maximal. En cas d'égalité, la dernière ligne physique gagne. Les clés exigées sont ok (nombre d'id finaux au statut OK), failed (liste triée des id finaux au statut FAIL), median_ms et p95_ms. Calcule les deux statistiques sur les seuls OK finaux. Pour la médiane paire, prends la moyenne des deux valeurs centrales. Pour le p95, prends la valeur au rang ceil(0.95*n) en commençant à 1. Aucune autre clé.
a,2,OK,20
b,1,FAIL,45
c,3,OK,40
d,1,OK,55
a,1,FAIL,19
e,2,FAIL,7
f,1,OK,8
g,2,OK,12
b,2,OK,100
c,3,FAIL,33
h,2,FAIL,60
e,2,OK,29
h,1,OK,90""",
    "review": """Revue de code. Le même cache Python est partagé entre threads, build peut échouer et peut être lent. Objectif : au plus un build simultané par clé, deux clés différentes doivent pouvoir avancer simultanément, un échec doit autoriser un nouvel essai. Écris en français en 120 mots maximum, sans code, un scénario concret qui démontre le bug puis une correction précisant le verrouillage, l'attente et la gestion d'exception. Aucune bibliothèque externe.
def get(k):
    if k not in cache:
        cache[k] = build(k)
    return cache[k]""",
}


def request(name):
    return {
        "model": "glimmer",
        "messages": [{"role": "user", "content": PROMPTS[name]}],
        "temperature": 0,
        "seed": 12345,
        "reasoning_effort": "low",
        "ignore_eos": False,
        "cache_prompt": False,
        "max_tokens": 2048,
    }


def _post(proc, endpoint, payload):
    with subprocess.Popen(
        [
            "curl",
            "-q",
            "--noproxy",
            "*",
            "-fsS",
            "--max-time",
            "300",
            "-H",
            "Content-Type: application/json",
            "--data-binary",
            "@-",
            bench.URL + endpoint,
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as call:
        pending = payload
        try:
            while True:
                try:
                    raw, _ = call.communicate(input=pending, timeout=1)
                    break
                except subprocess.TimeoutExpired:
                    # communicate() retains pending bytes across timeouts.
                    pending = None
                    bench.guard()
                    if proc.poll() is not None:
                        raise RuntimeError("server exited")
        finally:
            if call.poll() is None:
                call.terminate()
    if call.returncode:
        raise RuntimeError("HTTP error")
    return json.loads(raw)


def prefill_request(body, prompt):
    """Use the native completion endpoint only for the lab's text-only requests."""
    if (
        set(body) != set(request("queue"))
        or len(body["messages"]) != 1
        or set(body["messages"][0]) != {"role", "content"}
        or body["messages"][0]["role"] != "user"
        or not isinstance(body["messages"][0]["content"], str)
        or not prompt.endswith("<|eot|><|start|>assistant")
    ):
        raise ValueError("Expected a single Glimmer user turn without tools")
    return {
        "prompt": prompt + " to=user<|message|>",
        "n_predict": body["max_tokens"],
        **{k: body[k] for k in ("temperature", "seed", "ignore_eos", "cache_prompt")},
    }


def prefill_response(raw):
    """Expose the same termination and timing fields used by the chat trials."""
    if raw["truncated"] or raw["stop_type"] not in ("limit", "eos", "word"):
        raise ValueError("Unexpected completion stop or truncated input")
    return {
        "choices": [
            {
                "message": {"content": raw["content"]},
                "finish_reason": "length" if raw["stop_type"] == "limit" else "stop",
            }
        ],
        "usage": {
            "completion_tokens": raw["tokens_predicted"],
            "prompt_tokens": raw["tokens_evaluated"],
        },
        "timings": raw["timings"],
    }


def generate(proc, log, name, body=None, *, prefill=False):
    bench.guard()
    start = log.stat().st_size
    if body is None:
        body = request(name)
    payload = json.dumps(body, sort_keys=True).encode()
    t = time.monotonic()
    if prefill:
        prompt = _post(proc, "/apply-template", payload)["prompt"]
        native = json.dumps(prefill_request(body, prompt), sort_keys=True).encode()
        response = prefill_response(_post(proc, "/completion", native))
    else:
        response = _post(proc, "/v1/chat/completions", payload)
    wall = round(time.monotonic() - t, 4)
    choice = response["choices"][0]
    text = choice["message"].get("content") or ""
    timings = response["timings"]
    trace = log.read_bytes()[start:]
    bench.guard()
    return {
        **({"prefill": True} if prefill else {}),
        "task": name,
        "request_sha": hashlib.sha256(payload).hexdigest(),
        "text": text,
        "stop": choice["finish_reason"],
        "tokens": response["usage"]["completion_tokens"],
        "prompt_tokens": response["usage"]["prompt_tokens"],
        "evaluated": timings.get("prompt_n"),
        "cache_n": timings.get("cache_n"),
        "prompt_ms": round(timings["prompt_ms"], 2),
        "linear": trace.count(b"[pilot-linear]"),
        "wall": wall,
        "decode": round(timings["predicted_per_second"], 3),
        "draft": timings.get("draft_n", 0),
        "accepted": timings.get("draft_n_accepted", 0),
        "steps": trace.count(b"[spark-tree]"),
        "copies": trace.count(b"[spark-copy]"),
    }


def profile_command(profile, draft_opt=0, cost=None):
    cmd, env = bench.command(
        "reference" if profile == "classic" else profile,
        kernels="loop",
        cost=cost if profile == "code" else None,
    )
    if profile == "classic":
        del cmd[cmd.index("-md") : cmd.index("--jinja")]
    if profile == "code":
        env["DRAFTOPT"] = str(draft_opt)
    return cmd, env


def main():
    p = argparse.ArgumentParser()
    p.add_argument("tag")
    p.add_argument("profiles", nargs="+", choices=("classic", "reference", "code"))
    p.add_argument(
        "--code-draft-opt",
        type=int,
        default=0,
        help="Experimental draft kernel mask for code only",
    )
    p.add_argument("--code-cost", help="Three tree growth costs for code only")
    args = p.parse_args()
    if args.code_cost is not None:
        try:
            costs = [float(value) for value in args.code_cost.split(",")]
        except ValueError:
            p.error("Expected three decimal costs")
        if len(costs) != 3 or not all(0 <= value <= 5 for value in costs):
            p.error("Expected three costs in [0, 5]")
        args.code_cost = ",".join(map(str, costs))
    if "code" not in args.profiles and (args.code_cost or args.code_draft_opt):
        p.error("The overrides require the code profile")
    if not re.fullmatch("[a-zA-Z0-9_-]+", args.tag):
        p.error("Invalid tag")
    lock = (bench.LAB / "lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    if bench.shell("ss", "-H", "-ltn", f"sport = :{bench.PORT}"):
        raise SystemExit("Lab busy")
    with (bench.LAB / (args.tag + ".jsonl")).open("x") as out:
        for profile in args.profiles:
            cmd, env = profile_command(profile, args.code_draft_opt, args.code_cost)
            if (
                profile == "code"
                and not (bench.LAB / "tiles/libggml-cuda.so.1").is_file()
            ):
                raise SystemExit("Missing CUDA overlay")
            log = bench.LAB / (args.tag + "-" + profile + ".server")
            print(time.strftime("%T"), profile, "start", flush=True)
            with bench.server(cmd, env, log) as proc:
                bench.measure(proc, log, "warm", 24, 0, 1, False)
                for name in [*PROMPTS, "slots"]:
                    row = generate(proc, log, name)
                    if profile == "code":
                        row["code_draft_opt"] = int(env["DRAFTOPT"])
                        row["code_cost"] = env["SPARK_TREE_COST"]
                    if profile == "classic" and row["draft"]:
                        raise RuntimeError("unexpected draft")
                    if profile == "code" and not row["steps"]:
                        raise RuntimeError("no tree")
                    print(
                        json.dumps(dict(profile=profile, **row), ensure_ascii=False),
                        file=out,
                        flush=True,
                    )
                    print(
                        time.strftime("%T"),
                        profile,
                        name,
                        row["stop"],
                        row["tokens"],
                        row["decode"],
                        row["wall"],
                        row["copies"],
                        flush=True,
                    )
            time.sleep(2)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    main()
