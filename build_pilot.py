"""Build experimental libraries beside the engine. No in-place changes to the source or the current server."""

import shlex
import subprocess
from pathlib import Path

lab = Path(__file__).resolve().parent / ".lab"
build = lab / "build"
src = lab / "engine"
out = lab / "pilot"
out.mkdir(exist_ok=True)
commands = subprocess.check_output(
    ["ninja", "-t", "commands", "llama-server"], text=True, cwd=build
).splitlines()


def replace(text, old, new):
    if text.count(old) != 1:
        raise ValueError("Unexpected source revision: " + old)
    return text.replace(old, new)


def compile_file(path, text):
    file = out / path.name
    file.write_text(text)
    (command,) = [s for s in commands if s.endswith(" -c " + str(path))]
    args = shlex.split(command)
    obj = args[args.index("-o") + 1]
    dst = str(out / (path.name + ".o"))
    args = shlex.split(command.replace(obj, dst).replace(str(path), str(file)))
    subprocess.run(args + ["-I" + str(src / "src/models")], cwd=build, check=True)
    return obj, dst


def link(name, objs):
    (command,) = [s for s in commands if " -o bin/lib" + name + ".so." in s]
    args = shlex.split(command)
    if args[:2] != [":", "&&"] or args[-2:] != ["&&", ":"]:
        raise ValueError("unexpected link command")
    args = args[2:-2]
    for obj, dst in objs:
        if args.count(obj) != 1:
            raise ValueError("unexpected link input")
        args[args.index(obj)] = dst
    tmp = out / (name + ".tmp")
    args[args.index("-o") + 1] = str(tmp)
    subprocess.run(args, cwd=build, check=True)
    tmp.replace(out / ("lib" + name + ".so.1"))


def main():
    # Keep the full target head. In a DFlash2 selector-only pass, experiment
    # with a prefix of the draft vocabulary. IDs retain their original meaning.
    path = src / "src/models/dflash.cpp"
    anchor = "    auto * output = get_lm_head(*this, model);"
    code = replace(
        path.read_text(),
        anchor,
        anchor
        + r"""
    static const int limit = std::getenv("SPARK_HEAD_LIMIT") ? std::atoi(std::getenv("SPARK_HEAD_LIMIT")) : 0;
    if (model.dflash_selector_hidden && !model.d2t && n_outputs == 0 &&
        limit >= 8192 && limit % 256 == 0 && limit < output->ne[1] && output->ne[0] == 6656 &&
        output->type == GGML_TYPE_Q6_K && ggml_is_contiguous(output)) {
        output = ggml_view_2d(ctx0, output, output->ne[0], limit, output->nb[1], 0);
        if (std::getenv("SPARK_TRACE")) std::fprintf(stderr, "[pilot-head] rows=%d\n", limit);
    }""",
    )
    (out / path.name).write_text(code)
    (unity,) = [
        p
        for p in (build / "src/CMakeFiles/llama.dir/Unity").glob("*.cxx")
        if str(path) in p.read_text()
    ]
    lib = compile_file(
        unity, replace(unity.read_text(), str(path), str(out / path.name))
    )
    link("llama", [lib])
    # Only re-rank fixed branches on the greedy path. No changes to q,
    # the target distribution, rejection sampling or the commit operation.
    tree = src / "common/spec-tree.cpp"
    anchor = "            fill_row(lat, opt, nodes[v].depth, pred, hits[v], r);"
    code = replace(
        tree.read_text(),
        anchor,
        anchor
        + r"""
            static const float sharp = std::getenv("SPARK_SHARP") ? std::atof(std::getenv("SPARK_SHARP")) : 1.0f;
            static const float depth_factor = std::getenv("SPARK_REACH") ? std::atof(std::getenv("SPARK_REACH")) : 1.0f;
            if (!opt.draw && r.n > 0 && (sharp != 1.0f || depth_factor != 1.0f)) {
                float z = std::pow(r.rest, sharp);
                for (int k=0; k<r.n; ++k) z += r.p[k] = std::pow(r.p[k], sharp);
                if (z > 0) {
                    for (int k=0; k<r.n; ++k) r.p[k] = std::min(1.0f, depth_factor * r.p[k]/z);
                }
            }""",
    )
    obj = compile_file(tree, code)
    # Generic prompt lookup. Only a linear draft; the normal target still
    # decodes and verifies every position. No Glimmer drafter is involved.
    spec = src / "common/speculative.cpp"
    anchor = "            *dp.result = common_ngram_simple_draft(config, *dp.prompt, dp.id_last);"
    code = replace(
        spec.read_text(),
        anchor,
        r"""            static const int match = std::getenv("SPARK_LINEAR") ? std::atoi(std::getenv("SPARK_LINEAR")) : 0;
            if (match >= 4 && match <= 64 && dp.prompt && dp.n_max > 0) {
                auto span = spark::lookup(*dp.prompt, dp.id_last, match,
                    std::min({int(dp.n_max), int(params.size_m), 128}));
                if (span.size > 0) {
                    const auto first = dp.prompt->begin() + span.start;
                    dp.result->assign(first,first+span.size);
                    if (std::getenv("SPARK_TRACE")) std::fprintf(stderr, "[pilot-linear] rows=%d\n",span.size);
                }
                continue;
            }
"""
        + anchor,
    )
    other = compile_file(spec, code)
    link("llama-common", [obj, other])


if __name__ == "__main__":
    main()
