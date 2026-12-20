#pragma once
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <vector>

namespace spark {
// Estimated relative increase in cycle time when adding the next 8 rows.
// Unset means the upstream policy. Pick the values on a separate calibration set.
struct costs {
    double step[3]{};
    bool enabled = false;

    explicit costs(const char * value) {
        if (!value) return;
        char extra;
        if (std::sscanf(value, "%lf,%lf,%lf%c", &step[0], &step[1], &step[2], &extra) != 3) return;
        for (double x : step) if (!std::isfinite(x) || x < 0 || x > 5) return;
        enabled = true;
    }
};

// Compare expected tokens per millisecond at the two widths. Only use information
// available before the next draw. Never prune a candidate that was already drawn.
inline bool grow(const std::vector<float> & reach, float next, const costs & c, float fallback) {
    const auto n = reach.size();
    if (n != 8 && n != 16 && n != 24) return true;
    if (!c.enabled) return next > fallback;
    if (!(next > 0) || !std::isfinite(next)) return false;
    double mass = 0;
    for (float p : reach) mass += std::min(1.0f, std::max(0.0f, p));
    const double anchor = std::max(reach[n-4], next);
    const double ratio = std::sqrt(std::sqrt(next / anchor));
    double gain = 0, p = next;
    for (int i = 0; i < 8; ++i) {
        gain += p;
        p *= ratio;
    }
    return gain > mass * c.step[n / 8 - 1];
}

inline void record(size_t n) {
    static const bool trace = std::getenv("SPARK_TRACE") != nullptr;
    if (trace) std::fprintf(stderr, "[spark-tree] rows=%zu\n", n);
}
} // namespace spark
