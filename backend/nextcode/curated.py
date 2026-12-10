"""Curated LeetCode problem lists: Blind 75, NeetCode 150, Grind 75.

Each set contains problem slugs that are in the respective list.
The PROBLEM_META dict maps slug -> {topics, difficulty} for problems
that appear in *any* curated list, used for the recency topic signal.
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# Blind 75
# ---------------------------------------------------------------------------

BLIND_75: frozenset[str] = frozenset(
    [
        # Array
        "two-sum",
        "best-time-to-buy-and-sell-stock",
        "contains-duplicate",
        "product-of-array-except-self",
        "maximum-subarray",
        "maximum-product-subarray",
        "find-minimum-in-rotated-sorted-array",
        "search-in-rotated-sorted-array",
        "3sum",
        "container-with-most-water",
        # Binary / Bit Manipulation
        "sum-of-two-integers",
        "number-of-1-bits",
        "counting-bits",
        "missing-number",
        "reverse-bits",
        # Dynamic Programming
        "climbing-stairs",
        "coin-change",
        "longest-increasing-subsequence",
        "longest-common-subsequence",
        "word-break",
        "combination-sum-iv",
        "house-robber",
        "house-robber-ii",
        "decode-ways",
        "unique-paths",
        "jump-game",
        # Graph
        "clone-graph",
        "course-schedule",
        "pacific-atlantic-water-flow",
        "number-of-islands",
        "longest-consecutive-sequence",
        "alien-dictionary",
        "graph-valid-tree",
        "number-of-connected-components-in-an-undirected-graph",
        # Interval
        "insert-interval",
        "merge-intervals",
        "non-overlapping-intervals",
        "meeting-rooms",
        "meeting-rooms-ii",
        # Linked List
        "reverse-linked-list",
        "linked-list-cycle",
        "merge-two-sorted-lists",
        "merge-k-sorted-lists",
        "remove-nth-node-from-end-of-list",
        "reorder-list",
        # Matrix
        "set-matrix-zeroes",
        "spiral-matrix",
        "rotate-image",
        "word-search",
        # String
        "longest-substring-without-repeating-characters",
        "longest-repeating-character-replacement",
        "minimum-window-substring",
        "valid-anagram",
        "group-anagrams",
        "valid-parentheses",
        "valid-palindrome",
        "longest-palindromic-substring",
        "palindromic-substrings",
        "encode-and-decode-strings",
        # Tree
        "maximum-depth-of-binary-tree",
        "same-tree",
        "invert-binary-tree",
        "binary-tree-maximum-path-sum",
        "binary-tree-level-order-traversal",
        "serialize-and-deserialize-binary-tree",
        "subtree-of-another-tree",
        "construct-binary-tree-from-preorder-and-inorder-traversal",
        "validate-binary-search-tree",
        "kth-smallest-element-in-a-bst",
        "lowest-common-ancestor-of-a-binary-search-tree",
        "implement-trie-prefix-tree",
        # Heap
        "find-median-from-data-stream",
        # Trie / Backtracking
        "design-add-and-search-words-data-structure",
        "word-search-ii",
    ]
)

# ---------------------------------------------------------------------------
# NeetCode 150 (superset of Blind 75 with additional problems)
# ---------------------------------------------------------------------------

NEETCODE_150: frozenset[str] = frozenset(
    [
        # All Blind 75
        *BLIND_75,
        # Arrays & Hashing (extras)
        "top-k-frequent-elements",
        "valid-sudoku",
        # Two Pointers (extras)
        "two-sum-ii-input-array-is-sorted",
        "trapping-rain-water",
        # Sliding Window (extras)
        "permutation-in-string",
        "sliding-window-maximum",
        # Stack (extras)
        "min-stack",
        "evaluate-reverse-polish-notation",
        "generate-parentheses",
        "daily-temperatures",
        "car-fleet",
        "largest-rectangle-in-histogram",
        # Binary Search (extras)
        "binary-search",
        "search-a-2d-matrix",
        "koko-eating-bananas",
        "time-based-key-value-store",
        "median-of-two-sorted-arrays",
        # Linked List (extras)
        "copy-list-with-random-pointer",
        "add-two-numbers",
        "find-the-duplicate-number",
        "lru-cache",
        "reverse-nodes-in-k-group",
        # Trees (extras)
        "diameter-of-binary-tree",
        "balanced-binary-tree",
        "binary-tree-right-side-view",
        "count-good-nodes-in-binary-tree",
        "lowest-common-ancestor-of-a-binary-tree",
        # Heap / Priority Queue (extras)
        "kth-largest-element-in-a-stream",
        "last-stone-weight",
        "k-closest-points-to-origin",
        "kth-largest-element-in-an-array",
        "task-scheduler",
        "design-twitter",
        # Backtracking (extras)
        "subsets",
        "combination-sum",
        "permutations",
        "subsets-ii",
        "combination-sum-ii",
        "palindrome-partitioning",
        "letter-combinations-of-a-phone-number",
        "n-queens",
        # Graphs (extras)
        "max-area-of-island",
        "surrounded-regions",
        "rotting-oranges",
        "walls-and-gates",
        "course-schedule-ii",
        "redundant-connection",
        "word-ladder",
        # Advanced Graphs
        "reconstruct-itinerary",
        "min-cost-to-connect-all-points",
        "network-delay-time",
        "swim-in-rising-water",
        "cheapest-flights-within-k-stops",
        # DP 1D (extras)
        "min-cost-climbing-stairs",
        "partition-equal-subset-sum",
        # DP 2D (extras)
        "best-time-to-buy-and-sell-stock-with-cooldown",
        "coin-change-ii",
        "target-sum",
        "interleaving-string",
        "longest-increasing-path-in-a-matrix",
        "distinct-subsequences",
        "edit-distance",
        "burst-balloons",
        "regular-expression-matching",
        # Greedy (extras)
        "jump-game-ii",
        "gas-station",
        "hand-of-straights",
        "merge-triplets-to-form-target-triplet",
        "partition-labels",
        "valid-parenthesis-string",
        # Intervals (extras)
        "minimum-interval-to-include-each-query",
        # Math & Geometry
        "happy-number",
        "plus-one",
        "pow-x-n",
        "multiply-strings",
        "detect-squares",
        # Bit Manipulation (extras)
        "single-number",
        "reverse-integer",
    ]
)

# ---------------------------------------------------------------------------
# Grind 75
# ---------------------------------------------------------------------------

GRIND_75: frozenset[str] = frozenset(
    [
        # Week 1
        "two-sum",
        "valid-parentheses",
        "merge-two-sorted-lists",
        "best-time-to-buy-and-sell-stock",
        "valid-palindrome",
        "invert-binary-tree",
        "valid-anagram",
        "binary-search",
        "flood-fill",
        "lowest-common-ancestor-of-a-binary-search-tree",
        "balanced-binary-tree",
        "linked-list-cycle",
        "implement-queue-using-stacks",
        # Week 2
        "first-bad-version",
        "ransom-note",
        "climbing-stairs",
        "longest-palindrome",
        "reverse-linked-list",
        "majority-element",
        "add-binary",
        "diameter-of-binary-tree",
        "middle-of-the-linked-list",
        "maximum-depth-of-binary-tree",
        "contains-duplicate",
        "maximum-subarray",
        # Week 3
        "insert-interval",
        "01-matrix",
        "k-closest-points-to-origin",
        "longest-substring-without-repeating-characters",
        "3sum",
        "binary-tree-level-order-traversal",
        "clone-graph",
        "evaluate-reverse-polish-notation",
        # Week 4
        "course-schedule",
        "implement-trie-prefix-tree",
        "coin-change",
        "product-of-array-except-self",
        "min-stack",
        "validate-binary-search-tree",
        "number-of-islands",
        "rotting-oranges",
        # Week 5
        "search-in-rotated-sorted-array",
        "combination-sum",
        "permutations",
        "merge-intervals",
        "lowest-common-ancestor-of-a-binary-tree",
        "time-based-key-value-store",
        "accounts-merge",
        "sort-colors",
        # Week 6
        "word-break",
        "partition-equal-subset-sum",
        "string-to-integer-atoi",
        "spiral-matrix",
        "subsets",
        "binary-tree-right-side-view",
        "longest-palindromic-substring",
        "unique-paths",
        "construct-binary-tree-from-preorder-and-inorder-traversal",
        # Week 7
        "container-with-most-water",
        "letter-combinations-of-a-phone-number",
        "word-search",
        "find-all-anagrams-in-a-string",
        "minimum-height-trees",
        "task-scheduler",
        "lru-cache",
        # Week 8
        "kth-smallest-element-in-a-bst",
        "minimum-window-substring",
        "serialize-and-deserialize-binary-tree",
        "trapping-rain-water",
        "find-median-from-data-stream",
        "word-ladder",
        "basic-calculator",
        "maximum-profit-in-job-scheduling",
        "merge-k-sorted-lists",
        "largest-rectangle-in-histogram",
    ]
)

# ---------------------------------------------------------------------------
# Unified lookup: which lists is each slug in?
# ---------------------------------------------------------------------------


def get_curated_score(slug: str) -> int:
    """Return bonus points for a problem based on curated list membership."""
    score = 0
    if slug in BLIND_75:
        score += 30
    if slug in NEETCODE_150:
        score += 20
    if slug in GRIND_75:
        score += 10
    return score


def is_in_any_curated(slug: str) -> bool:
    return slug in BLIND_75 or slug in NEETCODE_150 or slug in GRIND_75


def curated_list_names(slug: str) -> list[str]:
    """Return list of curated list names this problem belongs to."""
    names = []
    if slug in BLIND_75:
        names.append("Blind 75")
    if slug in NEETCODE_150:
        names.append("NeetCode 150")
    if slug in GRIND_75:
        names.append("Grind 75")
    return names


# ---------------------------------------------------------------------------
# Problem → topic mapping (single source of truth)
# ---------------------------------------------------------------------------
# Used by analysis.py for the recency signal.  Every curated problem that maps
# to one of our tracked TOPIC_WEIGHTS slugs should appear here.
# NOTE: greedy is now a first-class tracked topic, so jump-game / jump-game-ii
# are classified as "greedy", not "dynamic-programming".

PROBLEM_DIFFICULTIES: dict[str, str] = {
    # Dynamic Programming
    "coin-change":                          "MEDIUM",
    "climbing-stairs":                      "EASY",
    "longest-increasing-subsequence":       "MEDIUM",
    "longest-common-subsequence":           "MEDIUM",
    "word-break":                           "MEDIUM",
    "combination-sum-iv":                   "MEDIUM",
    "house-robber":                         "MEDIUM",
    "house-robber-ii":                      "MEDIUM",
    "decode-ways":                          "MEDIUM",
    "unique-paths":                         "MEDIUM",
    "partition-equal-subset-sum":           "MEDIUM",
    "coin-change-ii":                       "MEDIUM",
    "edit-distance":                        "MEDIUM",
    "target-sum":                           "MEDIUM",
    "burst-balloons":                       "HARD",
    "regular-expression-matching":          "HARD",
    "interleaving-string":                  "HARD",
    "distinct-subsequences":               "HARD",
    "maximum-product-subarray":             "MEDIUM",
    "longest-palindromic-substring":        "MEDIUM",
    "palindromic-substrings":               "MEDIUM",
    "min-cost-climbing-stairs":             "EASY",
    "best-time-to-buy-and-sell-stock-with-cooldown": "MEDIUM",
    "longest-increasing-path-in-a-matrix": "HARD",
    # Greedy
    "jump-game":                            "MEDIUM",
    "jump-game-ii":                         "MEDIUM",
    "gas-station":                          "MEDIUM",
    "hand-of-straights":                    "MEDIUM",
    "merge-triplets-to-form-target-triplet": "MEDIUM",
    "partition-labels":                     "MEDIUM",
    "valid-parenthesis-string":             "MEDIUM",
    "majority-element":                     "EASY",
    "maximum-subarray":                     "MEDIUM",
    # Graph
    "number-of-islands":                    "MEDIUM",
    "clone-graph":                          "MEDIUM",
    "course-schedule":                      "MEDIUM",
    "course-schedule-ii":                   "MEDIUM",
    "pacific-atlantic-water-flow":          "MEDIUM",
    "longest-consecutive-sequence":         "MEDIUM",
    "alien-dictionary":                     "HARD",
    "graph-valid-tree":                     "MEDIUM",
    "word-ladder":                          "HARD",
    "rotting-oranges":                      "MEDIUM",
    "surrounded-regions":                   "MEDIUM",
    "max-area-of-island":                   "MEDIUM",
    "network-delay-time":                   "MEDIUM",
    "min-cost-to-connect-all-points":       "MEDIUM",
    "swim-in-rising-water":                 "HARD",
    "cheapest-flights-within-k-stops":      "MEDIUM",
    "reconstruct-itinerary":                "HARD",
    # Union-Find
    "redundant-connection":                 "MEDIUM",
    "number-of-connected-components-in-an-undirected-graph": "MEDIUM",
    "accounts-merge":                       "MEDIUM",
    # Tree
    "maximum-depth-of-binary-tree":         "EASY",
    "same-tree":                            "EASY",
    "invert-binary-tree":                   "EASY",
    "binary-tree-maximum-path-sum":         "HARD",
    "binary-tree-level-order-traversal":    "MEDIUM",
    "serialize-and-deserialize-binary-tree": "HARD",
    "subtree-of-another-tree":              "EASY",
    "construct-binary-tree-from-preorder-and-inorder-traversal": "MEDIUM",
    "validate-binary-search-tree":          "MEDIUM",
    "kth-smallest-element-in-a-bst":        "MEDIUM",
    "lowest-common-ancestor-of-a-binary-search-tree": "EASY",
    "lowest-common-ancestor-of-a-binary-tree": "MEDIUM",
    "diameter-of-binary-tree":              "EASY",
    "balanced-binary-tree":                 "EASY",
    "binary-tree-right-side-view":          "MEDIUM",
    "count-good-nodes-in-binary-tree":      "MEDIUM",
    # Binary Search
    "binary-search":                        "EASY",
    "find-minimum-in-rotated-sorted-array": "MEDIUM",
    "search-in-rotated-sorted-array":       "MEDIUM",
    "search-a-2d-matrix":                   "MEDIUM",
    "koko-eating-bananas":                  "MEDIUM",
    "time-based-key-value-store":           "MEDIUM",
    "median-of-two-sorted-arrays":          "HARD",
    # Backtracking
    "combination-sum":                      "MEDIUM",
    "combination-sum-ii":                   "MEDIUM",
    "permutations":                         "MEDIUM",
    "subsets":                              "MEDIUM",
    "subsets-ii":                           "MEDIUM",
    "word-search":                          "MEDIUM",
    "palindrome-partitioning":              "MEDIUM",
    "letter-combinations-of-a-phone-number": "MEDIUM",
    "n-queens":                             "HARD",
    # Sliding Window
    "longest-substring-without-repeating-characters": "MEDIUM",
    "longest-repeating-character-replacement": "MEDIUM",
    "minimum-window-substring":             "HARD",
    "permutation-in-string":               "MEDIUM",
    "sliding-window-maximum":               "HARD",
    # Two Pointers
    "valid-palindrome":                     "EASY",
    "two-sum-ii-input-array-is-sorted":     "MEDIUM",
    "3sum":                                 "MEDIUM",
    "container-with-most-water":            "MEDIUM",
    "trapping-rain-water":                  "HARD",
    # Stack
    "valid-parentheses":                    "EASY",
    "min-stack":                            "MEDIUM",
    "evaluate-reverse-polish-notation":     "MEDIUM",
    "generate-parentheses":                 "MEDIUM",
    "daily-temperatures":                   "MEDIUM",
    "car-fleet":                            "MEDIUM",
    "largest-rectangle-in-histogram":       "HARD",
    # Heap / Priority Queue
    "find-median-from-data-stream":         "HARD",
    "kth-largest-element-in-a-stream":      "EASY",
    "k-closest-points-to-origin":           "MEDIUM",
    "kth-largest-element-in-an-array":      "MEDIUM",
    "task-scheduler":                       "MEDIUM",
    "merge-k-sorted-lists":                 "HARD",
    "last-stone-weight":                    "EASY",
    "top-k-frequent-elements":              "MEDIUM",
    # Trie
    "implement-trie-prefix-tree":           "MEDIUM",
    "design-add-and-search-words-data-structure": "MEDIUM",
    "word-search-ii":                       "HARD",
    # Linked List
    "reverse-linked-list":                  "EASY",
    "linked-list-cycle":                    "EASY",
    "merge-two-sorted-lists":               "EASY",
    "remove-nth-node-from-end-of-list":     "MEDIUM",
    "reorder-list":                         "MEDIUM",
    "copy-list-with-random-pointer":        "MEDIUM",
    "add-two-numbers":                      "MEDIUM",
    "find-the-duplicate-number":            "MEDIUM",
    "lru-cache":                            "MEDIUM",
    "reverse-nodes-in-k-group":             "HARD",
    # Array
    "contains-duplicate":                   "EASY",
    "product-of-array-except-self":         "MEDIUM",
    "best-time-to-buy-and-sell-stock":      "EASY",
    # Hash Table
    "two-sum":                              "EASY",
    "valid-sudoku":                         "MEDIUM",
    # String
    "valid-anagram":                        "EASY",
    "group-anagrams":                       "MEDIUM",
    "encode-and-decode-strings":            "MEDIUM",
    # Bit Manipulation
    "sum-of-two-integers":                  "MEDIUM",
    "number-of-1-bits":                     "EASY",
    "counting-bits":                        "EASY",
    "missing-number":                       "EASY",
    "reverse-bits":                         "EASY",
    "single-number":                        "EASY",
}

PROBLEM_TOPICS: dict[str, str] = {
    # Dynamic Programming
    "coin-change":                          "dynamic-programming",
    "climbing-stairs":                      "dynamic-programming",
    "longest-increasing-subsequence":       "dynamic-programming",
    "longest-common-subsequence":           "dynamic-programming",
    "word-break":                           "dynamic-programming",
    "combination-sum-iv":                   "dynamic-programming",
    "house-robber":                         "dynamic-programming",
    "house-robber-ii":                      "dynamic-programming",
    "decode-ways":                          "dynamic-programming",
    "unique-paths":                         "dynamic-programming",
    "partition-equal-subset-sum":           "dynamic-programming",
    "coin-change-ii":                       "dynamic-programming",
    "edit-distance":                        "dynamic-programming",
    "target-sum":                           "dynamic-programming",
    "burst-balloons":                       "dynamic-programming",
    "regular-expression-matching":          "dynamic-programming",
    "interleaving-string":                  "dynamic-programming",
    "distinct-subsequences":               "dynamic-programming",
    "maximum-product-subarray":             "dynamic-programming",
    "longest-palindromic-substring":        "dynamic-programming",
    "palindromic-substrings":               "dynamic-programming",
    "min-cost-climbing-stairs":             "dynamic-programming",
    "best-time-to-buy-and-sell-stock-with-cooldown": "dynamic-programming",
    "longest-increasing-path-in-a-matrix": "dynamic-programming",
    # Greedy (formerly misclassified as DP)
    "jump-game":                            "greedy",
    "jump-game-ii":                         "greedy",
    "gas-station":                          "greedy",
    "hand-of-straights":                    "greedy",
    "merge-triplets-to-form-target-triplet": "greedy",
    "partition-labels":                     "greedy",
    "valid-parenthesis-string":             "greedy",
    "majority-element":                     "greedy",
    "maximum-subarray":                     "greedy",
    # Graph
    "number-of-islands":                    "graph",
    "clone-graph":                          "graph",
    "course-schedule":                      "graph",
    "course-schedule-ii":                   "graph",
    "pacific-atlantic-water-flow":          "graph",
    "longest-consecutive-sequence":         "graph",
    "alien-dictionary":                     "graph",
    "graph-valid-tree":                     "graph",
    "word-ladder":                          "graph",
    "rotting-oranges":                      "graph",
    "surrounded-regions":                   "graph",
    "max-area-of-island":                   "graph",
    "network-delay-time":                   "graph",
    "min-cost-to-connect-all-points":       "graph",
    "swim-in-rising-water":                 "graph",
    "cheapest-flights-within-k-stops":      "graph",
    "reconstruct-itinerary":                "graph",
    # Union-Find
    "redundant-connection":                 "union-find",
    "number-of-connected-components-in-an-undirected-graph": "union-find",
    "accounts-merge":                       "union-find",
    # Tree
    "maximum-depth-of-binary-tree":         "tree",
    "same-tree":                            "tree",
    "invert-binary-tree":                   "tree",
    "binary-tree-maximum-path-sum":         "tree",
    "binary-tree-level-order-traversal":    "tree",
    "serialize-and-deserialize-binary-tree": "tree",
    "subtree-of-another-tree":              "tree",
    "construct-binary-tree-from-preorder-and-inorder-traversal": "tree",
    "validate-binary-search-tree":          "tree",
    "kth-smallest-element-in-a-bst":        "tree",
    "lowest-common-ancestor-of-a-binary-search-tree": "tree",
    "lowest-common-ancestor-of-a-binary-tree": "tree",
    "diameter-of-binary-tree":              "tree",
    "balanced-binary-tree":                 "tree",
    "binary-tree-right-side-view":          "tree",
    "count-good-nodes-in-binary-tree":      "tree",
    # Binary Search
    "binary-search":                        "binary-search",
    "find-minimum-in-rotated-sorted-array": "binary-search",
    "search-in-rotated-sorted-array":       "binary-search",
    "search-a-2d-matrix":                   "binary-search",
    "koko-eating-bananas":                  "binary-search",
    "time-based-key-value-store":           "binary-search",
    "median-of-two-sorted-arrays":          "binary-search",
    # Backtracking
    "combination-sum":                      "backtracking",
    "combination-sum-ii":                   "backtracking",
    "permutations":                         "backtracking",
    "subsets":                              "backtracking",
    "subsets-ii":                           "backtracking",
    "word-search":                          "backtracking",
    "palindrome-partitioning":              "backtracking",
    "letter-combinations-of-a-phone-number": "backtracking",
    "n-queens":                             "backtracking",
    # Sliding Window
    "longest-substring-without-repeating-characters": "sliding-window",
    "longest-repeating-character-replacement": "sliding-window",
    "minimum-window-substring":             "sliding-window",
    "permutation-in-string":               "sliding-window",
    "sliding-window-maximum":               "sliding-window",
    # Two Pointers
    "valid-palindrome":                     "two-pointers",
    "two-sum-ii-input-array-is-sorted":     "two-pointers",
    "3sum":                                 "two-pointers",
    "container-with-most-water":            "two-pointers",
    "trapping-rain-water":                  "two-pointers",
    # Stack
    "valid-parentheses":                    "stack",
    "min-stack":                            "stack",
    "evaluate-reverse-polish-notation":     "stack",
    "generate-parentheses":                 "stack",
    "daily-temperatures":                   "stack",
    "car-fleet":                            "stack",
    "largest-rectangle-in-histogram":       "stack",
    # Heap / Priority Queue
    "find-median-from-data-stream":         "heap-priority-queue",
    "kth-largest-element-in-a-stream":      "heap-priority-queue",
    "k-closest-points-to-origin":           "heap-priority-queue",
    "kth-largest-element-in-an-array":      "heap-priority-queue",
    "task-scheduler":                       "heap-priority-queue",
    "merge-k-sorted-lists":                 "heap-priority-queue",
    "last-stone-weight":                    "heap-priority-queue",
    "top-k-frequent-elements":              "heap-priority-queue",
    # Trie
    "implement-trie-prefix-tree":           "trie",
    "design-add-and-search-words-data-structure": "trie",
    "word-search-ii":                       "trie",
    # Linked List
    "reverse-linked-list":                  "linked-list",
    "linked-list-cycle":                    "linked-list",
    "merge-two-sorted-lists":               "linked-list",
    "remove-nth-node-from-end-of-list":     "linked-list",
    "reorder-list":                         "linked-list",
    "copy-list-with-random-pointer":        "linked-list",
    "add-two-numbers":                      "linked-list",
    "find-the-duplicate-number":            "linked-list",
    "lru-cache":                            "linked-list",
    "reverse-nodes-in-k-group":             "linked-list",
    # Array
    "contains-duplicate":                   "array",
    "product-of-array-except-self":         "array",
    "best-time-to-buy-and-sell-stock":      "array",
    # Hash Table
    "two-sum":                              "hash-table",
    "valid-sudoku":                         "hash-table",
    # String
    "valid-anagram":                        "string",
    "group-anagrams":                       "string",
    "encode-and-decode-strings":            "string",
    # Bit Manipulation
    "sum-of-two-integers":                  "bit-manipulation",
    "number-of-1-bits":                     "bit-manipulation",
    "counting-bits":                        "bit-manipulation",
    "missing-number":                       "bit-manipulation",
    "reverse-bits":                         "bit-manipulation",
    "single-number":                        "bit-manipulation",
}
