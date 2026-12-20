#pragma once
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <vector>

namespace spark {
struct span {
    int start = 0, size = 0, matched = 0;
};

// Search only committed history. Prefer the most recent longest match. Neither
// the proposal nor the previous occurrence may overlap the suffix being matched.
template<class T>
span lookup(const std::vector<T> & history, T last, int threshold, int limit) {
    span best;
    const int end = int(history.size());
    if (threshold < 4 || threshold > 64 || limit < 4) return best;
    for (int i = end - threshold - 4; i >= threshold - 1; --i) {
        if (history[i] != last) continue;
        int len = 1;
        while (len < 64 && len <= i && end-i-len >= 4 && history[i-len] == history[end-len]) ++len;
        if (len >= threshold && len > best.matched) {
            best = {i + 1, std::min(limit, end - i - len), len};
            if (len == 64) break;
        }
    }
    return best;
}

// Each request has its own cursor. If the target changes a token after a
// long verified run, try continuing at the aligned position once. This helps
// substitutions. Insertions/deletions fall back to the ordinary tree on a miss.
struct cursor {
    int source = 0, offset = -1, previous = 0, proposed = 0;
};

// Called before sampling or running the draft network. A node with drawn=-1
// is just a guess. The target samples every position and decides when to stop.
template<class Params>
bool propose(Params & dp, int rows, int threshold, int width, cursor * state = nullptr) {
    if (!dp.result_tree || !dp.prompt || !dp.result || !dp.result->empty() ||
        !dp.result_tree->empty() || threshold == 0) return false;
    const int limit = std::min({int(dp.n_max), rows-1, width-1});
    if (limit < 4 || threshold < 4 || threshold > 64) return false;
    const int end = int(dp.prompt->size());
    auto hit = lookup(*dp.prompt, dp.id_last, threshold, limit);
    if (state) {
        const int delta = end - state->previous;
        const int next = state->offset + delta;
        if (hit.start + hit.size > state->source) {
            hit.size = std::max(0, state->source - hit.start);
        }
        if (!hit.size && state->offset >= 0 && delta >= 12 && delta <= state->proposed + 1 &&
            next >= 0 && next + 4 <= state->source && state->source <= end) {
            hit = {next, std::min(limit, state->source-next), 0};
        }
        state->offset = hit.size >= 4 && hit.matched ? hit.start : -1;
        state->proposed = hit.size;
        state->previous = end;
    }
    if (hit.size < 4) return false;
    auto & nodes = dp.result_tree->nodes;
    nodes.resize(hit.size+1);
    nodes[0].id = dp.id_last;
    for (int k=0; k<hit.size; ++k) {
        auto & node = nodes[k+1];
        node.id = (*dp.prompt)[hit.start+k];
        node.parent = k;
        node.depth = k+1;
        dp.result->push_back(node.id);
    }
    if (std::getenv("SPARK_TRACE")) {
        std::fprintf(stderr, "[spark-tree] rows=%zu\n[spark-copy] match=%d\n", nodes.size(), hit.matched);
    }
    return true;
}
} // namespace spark
