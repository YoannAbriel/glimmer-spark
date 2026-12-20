#include "budget.hpp"
#include <cassert>
#include <limits>

int main() {
    using namespace spark;
    for (auto s : {"1,2","-1,0,0","0,1,nan","1,2,3,4","", "1,2,6"}) assert(!costs(s).enabled);
    const costs upstream(nullptr), budget("0.18,0.10,0.09");
    assert(budget.enabled && !upstream.enabled);
    for (int n : {8,16,24}) {
        std::vector<float> high(n, 0.9f), low(n, 0.1f);
        high[0] = low[0] = 1;
        assert(grow(high, .8f, budget, 1));
        assert(!grow(low, .0001f, budget, 0));
        assert(!grow(low, std::numeric_limits<float>::quiet_NaN(), budget, 0));
        for (float x : {.0f,.01f,.02f,.5f}) assert(grow(low,x,upstream,.01f) == (x > .01f));
    }
    assert(!grow(std::vector<float>(8,1),0,budget,0));
    assert(grow(std::vector<float>(7,1),0,budget,0));
}
