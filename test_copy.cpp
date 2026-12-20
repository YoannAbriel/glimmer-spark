#include "copy.hpp"
#include <cassert>
#include <numeric>
#include <random>

struct Node {
    int id = -1, parent = -1, depth = 0, drawn = -1;
};
struct Tree {
    std::vector<Node> nodes;
    bool empty() const { return nodes.empty(); }
};
struct Request {
    Tree *result_tree;
    std::vector<int> *prompt, *result;
    int id_last, n_max;
};

int main() {
    std::vector<int> history(400), result;
    std::iota(history.begin(), history.end(), 0);
    for (int i=0; i<11; i++) history.push_back(i);
    Tree tree;
    Request dp{&tree, &history, &result, 11, 500};
    assert(!spark::propose(dp, 64, 0, 64));
    assert(!spark::propose(dp, 64, 13, 64));
    assert(spark::propose(dp, 64, 12, 128));
    assert(!spark::propose(dp, 64, 12, 128));
    assert(tree.nodes.size() == 64 && tree.nodes.front().id == 11);
    for (int i=1; i<64; i++) {
        auto n = tree.nodes[i];
        assert(n.drawn == -1 && n.depth == i && n.parent == i-1);
        assert(n.id == 11+i && n.id == result[i-1]);
    }
    result.clear();
    tree.nodes.clear();
    dp.n_max=3;
    assert(!spark::propose(dp, 128, 12, 128));
    dp.n_max=9;
    assert(spark::propose(dp, 128, 12, 128) && result.size()==9);
    result.clear();
    tree.nodes.clear();
    dp.n_max = 200;
    spark::cursor state{400};
    assert(spark::propose(dp, 128, 12, 128, &state));
    result.clear();
    tree.nodes.clear();
    for (int i=11; i<42; ++i) history.push_back(i);
    dp.id_last = 900;
    assert(spark::propose(dp, 128, 12, 128, &state));
    assert(result[0] == 43 && result.size() == 127);
    result.clear();
    tree.nodes.clear();
    history.push_back(900);
    dp.id_last = 901;
    assert(!spark::propose(dp, 128, 12, 128, &state));
    std::mt19937 rng(321);
    for (int t=0; t<4000; ++t) {
        int n = rng()%400, threshold = 4+rng()%13, limit = rng()%256, last = rng()%2;
        std::vector<int> text(n);
        for (int & v: text) v = rng()%2;
        auto m = spark::lookup(text,last,threshold,limit);
        if (!m.size) continue;
        assert(m.size <= limit && m.start >= m.matched && m.matched >= threshold);
        assert(m.start+m.size <= n+1-m.matched && text[m.start-1] == last);
        for (int j=1; j<m.matched; j++) assert(text[m.start-1-j] == text[n-j]);
    }
}
