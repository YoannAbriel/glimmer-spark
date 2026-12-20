"""Use only a preinstalled Python image, never a host interpreter or a bind mount."""

import json
import subprocess


def image_id(name):
    if not name or name.startswith("-"):
        raise ValueError("Invalid image")
    image = json.loads(subprocess.check_output(["docker", "image", "inspect", name]))[0]
    if image["Config"].get("Volumes"):
        raise ValueError("Image declares volumes")
    return image["Id"]


def isolated(image, script, data):
    cmd = [
        "docker",
        "run",
        "--rm",
        "-i",
        "--pull=never",
        "--runtime=runc",
        "--network=none",
        "--user=65534:65534",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--pids-limit=12",
        "--cpus=1",
        "--memory=256m",
        "--ulimit=cpu=40:45",
        "--tmpfs=/work:rw,noexec,nosuid,nodev,size=8m,mode=1777",
        "--workdir=/work",
        "--log-driver=none",
        "--entrypoint=python3",
        image,
        "-IS",
        "-c",
        script,
        "--inside-container",
    ]
    out = subprocess.run(
        cmd,
        check=False,
        input=json.dumps(data).encode(),
        timeout=60,
        capture_output=True,
    )
    if out.returncode in (125, 126, 127):
        raise RuntimeError("Container configuration failed")
    if out.returncode or len(out.stdout) > 65536:
        return None
    try:
        return json.loads(out.stdout)
    except (UnicodeError, ValueError, RecursionError):
        return None
