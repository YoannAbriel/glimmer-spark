"""Resolve the physical GPU used by the isolated build and launchers."""

import argparse
import csv
import os
import re
import subprocess
from dataclasses import dataclass


@dataclass(frozen=True)
class Card:
    index: str
    name: str
    arch: str

    @property
    def spark(self):
        return "GB10" in self.name.upper() and self.arch == "121"


def select(lines, device=None):
    cards = []
    for row in csv.reader(lines.splitlines(), skipinitialspace=True):
        if not row:
            continue
        index, name, cc = (part.strip() for part in row)
        if device is not None and device != index:
            continue
        if not index.isdecimal() or not re.fullmatch(r"[1-9][0-9]?\.[0-9]", cc):
            raise ValueError("Cannot determine CUDA compute capability")
        cards.append(Card(index, name, cc.replace(".", "")))
    if len(cards) != 1:
        raise ValueError("Select one physical GPU with CUDA_VISIBLE_DEVICES=<index>")
    return cards[0]


def detect():
    output = subprocess.check_output(
        ["nvidia-smi", "--query-gpu=index,name,compute_cap", "--format=csv,noheader"],
        text=True,
        timeout=10,
    )
    return select(output, os.environ.get("CUDA_VISIBLE_DEVICES"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--arch", action="store_true")
    args = parser.parse_args()
    try:
        card = detect()
    except (OSError, ValueError, subprocess.SubprocessError) as ex:
        raise SystemExit(str(ex)) from ex
    print(
        card.arch
        if args.arch
        else f"GPU {card.index} {card.name} sm_{card.arch} ({'GB10' if card.spark else 'generic'})"
    )
