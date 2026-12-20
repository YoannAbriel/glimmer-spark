"""Build the pilot overlay from the engine's generated Ninja commands."""

import shlex
import subprocess

from adapt import ENGINE, overlay, write_changed

LAB = ENGINE.parent
BUILD = LAB / "build"


def ninja_commands(target):
    lines = subprocess.check_output(
        ["ninja", "-t", "commands", target], text=True, cwd=BUILD
    ).splitlines()
    return [shlex.split(line) for line in lines]


def argument(args, flag):
    if args.count(flag) != 1 or args[-1] == flag:
        raise ValueError(f"Expected exactly one {flag} argument")
    return args.index(flag) + 1


def compile_command(commands, path, out):
    matches = [args for args in commands if "-c" in args and str(path) in args]
    if len(matches) != 1:
        raise ValueError(f"Expected one compile command for {path}")
    args = matches[0].copy()
    source = argument(args, "-c")
    if args[source] != str(path):
        raise ValueError(f"Unexpected compile input for {path}")
    args[source] = str(out / path.name)
    obj = args[argument(args, "-o")]
    dst = str(out / (path.name + ".o"))
    for flag, suffix in (("-o", ""), ("-MT", ""), ("-MF", ".d")):
        if flag in args:
            idx = argument(args, flag)
            if args[idx] != obj + suffix:
                raise ValueError(f"Unexpected {flag} for {path}")
            args[idx] = dst + suffix
    return args, obj, dst


def compile_file(commands, path, out, flags=()):
    args, obj, dst = compile_command(commands, path, out)
    subprocess.run([*args, *flags], cwd=BUILD, check=True)
    return obj, dst


def link(commands, name, out, objs):
    prefix = f"bin/lib{name}.so."
    matches = [
        args
        for args in commands
        if "-o" in args and args[args.index("-o") + 1].startswith(prefix)
    ]
    if len(matches) != 1:
        raise ValueError(f"Expected one link command for {name}")
    args = matches[0]
    if args[:2] != [":", "&&"] or args[-2:] != ["&&", ":"]:
        raise ValueError("Unexpected link command")
    args = args[2:-2]
    for obj, dst in objs:
        if args.count(obj) != 1:
            raise ValueError(f"Unexpected link input for {obj}")
        args[args.index(obj)] = dst
    tmp = out / (name + ".tmp")
    args[argument(args, "-o")] = str(tmp)
    subprocess.run(args, cwd=BUILD, check=True)
    tmp.replace(out / ("lib" + name + ".so.1"))


def unity_source(directory, source, out):
    """Redirect one complete include directive in a copy of CMake's unity file."""
    matches = []
    for unit in directory.glob("*.cxx"):
        lines = unit.read_text().splitlines(keepends=True)
        for index, line in enumerate(lines):
            if line.strip() == f'#include "{source}"':
                matches.append((unit, lines, index))
    if len(matches) != 1:
        raise ValueError(f"Expected one unity include for {source}")
    unit, lines, index = matches[0]
    lines[index] = f'#include "{out / source.name}"\n'
    write_changed(out / unit.name, "".join(lines).encode())
    return unit


def main():
    out = LAB / "pilot"
    overlay("pilot", out)
    commands = ninja_commands("llama-server")
    models = ENGINE / "src/models"
    unity = unity_source(
        BUILD / "src/CMakeFiles/llama.dir/Unity", models / "dflash.cpp", out
    )
    lib = compile_file(commands, unity, out, ["-I" + str(models)])
    link(commands, "llama", out, [lib])
    objs = [
        compile_file(commands, ENGINE / "common" / name, out)
        for name in ("spec-tree.cpp", "speculative.cpp")
    ]
    link(commands, "llama-common", out, objs)


if __name__ == "__main__":
    main()
