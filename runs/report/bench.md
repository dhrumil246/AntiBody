# Benchmark — n=30 per model, seed=1

Time to verified swap is measured from the start of the break (inject); detect→swap subtracts detection time.

## Model `firerouter`

| incident | bug | healed | ms to first candidate | ms to verified swap | detect→swap ms | failed / total |
|---|---|---|---|---|---|---|
| 1:0 | status_code (shop/app.py:115) | yes (agent-7) | 2500 | 4764 | 3803 | 0 / 454 |
| 1:1 | swap_arith (shop/pricing.py:2) | yes (agent-4) | 2509 | 21225 | 20222 | 0 / 2806 |
| 1:2 | return_none (shop/app.py:139) | yes (agent-5) | 2553 | 4845 | 3871 | 0 / 426 |
| 1:3 | delete_stmt (shop/app.py:73) | yes (agent-3) | 2829 | 3937 | 2937 | 96 / 164 |
| 1:4 | sql_clause (shop/app.py:60) | yes (agent-5) | 4025 | 5064 | 2963 | 133 / 435 |
| 1:5 | delete_stmt (shop/app.py:84) | yes (agent-5) | 2751 | 3952 | 2953 | 12 / 411 |
| 1:6 | swap_arith (shop/pricing.py:11) | yes (agent-6) | 3078 | 4238 | 2650 | 0 / 406 |
| 1:7 | delete_stmt (shop/app.py:198) | no | 3499 | 5231 | 3521 | 61 / 515 |
| 1:8 | delete_stmt (shop/app.py:13) | yes (agent-6) | 2436 | 7927 | 7308 | 314 / 327 |
| 1:9 | return_none (shop/app.py:85) | yes (agent-6) | 5004 | 6317 | 2885 | 0 / 443 |
| 1:10 | off_by_one (shop/app.py:113) | yes (agent-1) | 3373 | 4516 | 2912 | 0 / 445 |
| 1:11 | return_none (shop/pricing.py:2) | yes (agent-4) | 2691 | 4018 | 2942 | 0 / 402 |
| 1:12 | swap_arith (shop/app.py:49) | yes (agent-1) | 3012 | 21766 | 20219 | 0 / 2664 |
| 1:13 | delete_stmt (shop/app.py:147) | yes (agent-5) | 3495 | 4968 | 3310 | 8 / 105 |
| 1:14 | drop_none_check (shop/app.py:116) | yes (agent-6) | 2810 | 4223 | 3209 | 0 / 474 |
| 1:15 | return_none (shop/pricing.py:12) | yes (agent-6) | 2527 | 3613 | 2640 | 27 / 292 |
| 1:16 | delete_stmt (shop/app.py:72) | yes (agent-6) | 3437 | 4492 | 2904 | 109 / 180 |
| 1:17 | delete_stmt (shop/app.py:50) | yes (agent-6) | 5077 | 7169 | 3762 | 6 / 99 |
| 1:18 | return_none (shop/app.py:15) | yes (agent-6) | 2198 | 3288 | 2686 | 111 / 129 |
| 1:19 | delete_stmt (shop/app.py:75) | yes (agent-7) | 2735 | 3750 | 2777 | 0 / 137 |
| 1:20 | delete_stmt (shop/app.py:92) | yes (agent-5) | 2570 | 3683 | 2703 | 0 / 405 |
| 1:21 | delete_stmt (shop/app.py:134) | yes (agent-6) | 4075 | 5169 | 2782 | 23 / 422 |
| 1:22 | return_none (shop/app.py:173) | no | 2545 | 21231 | 20282 | 0 / 2791 |
| 1:23 | return_none (shop/pricing.py:11) | yes (agent-7) | 3567 | 17082 | 15280 | 0 / 2036 |
| 1:24 | sql_clause (shop/app.py:30) | yes (agent-8) | 4999 | 6588 | 3464 | 20 / 140 |
| 1:25 | delete_stmt (shop/app.py:74) | yes (agent-6) | 2771 | 4011 | 3113 | 0 / 145 |
| 1:26 | sql_clause (shop/app.py:104) | yes (agent-7) | 3302 | 4557 | 2969 | 74 / 365 |
| 1:27 | delete_stmt (shop/app.py:205) | yes (agent-7) | 3692 | 21806 | 20227 | 329 / 2702 |
| 1:28 | delete_stmt (shop/app.py:80) | yes (agent-7) | 2804 | 21359 | 20295 | 111 / 2562 |
| 1:29 | delete_stmt (shop/app.py:82) | no | 3115 | 21289 | 20261 | 69 / 2835 |

- Heal rate: 27/30 (90%)
- Median ms to first candidate: 2829
- Median ms to verified swap: 4764
- Median detect→swap ms: 2969
- Failed requests: 1503 of 25717

## Model `nexus`

| incident | bug | healed | ms to first candidate | ms to verified swap | detect→swap ms | failed / total |
|---|---|---|---|---|---|---|
| 1:0 | status_code (shop/app.py:115) | yes (agent-6) | 2902 | 5300 | 4173 | 0 / 427 |
| 1:1 | swap_arith (shop/pricing.py:2) | yes (agent-6) | 2103 | 4740 | 3745 | 0 / 422 |
| 1:2 | return_none (shop/app.py:139) | yes (agent-4) | 2840 | 4800 | 3807 | 0 / 385 |
| 1:3 | delete_stmt (shop/app.py:73) | yes (agent-2) | 2566 | 4164 | 3086 | 103 / 151 |
| 1:4 | sql_clause (shop/app.py:60) | yes (agent-3) | 3480 | 4788 | 2639 | 121 / 369 |
| 1:5 | delete_stmt (shop/app.py:84) | yes (agent-2) | 2347 | 3403 | 2396 | 10 / 330 |
| 1:6 | swap_arith (shop/pricing.py:11) | yes (agent-7) | 3211 | 4339 | 2532 | 0 / 373 |
| 1:7 | delete_stmt (shop/app.py:198) | yes (agent-5) | 3011 | 4187 | 2580 | 44 / 351 |
| 1:8 | delete_stmt (shop/app.py:13) | yes (agent-7) | 2197 | 3397 | 2658 | 115 / 132 |
| 1:9 | return_none (shop/app.py:85) | yes (agent-3) | 5404 | 24385 | 20296 | 0 / 2530 |
| 1:10 | off_by_one (shop/app.py:113) | yes (agent-3) | 2830 | 3887 | 2249 | 0 / 364 |
| 1:11 | return_none (shop/pricing.py:2) | no | 2098 | 3169 | 2266 | 34 / 290 |
| 1:12 | swap_arith (shop/app.py:49) | yes (agent-5) | 3016 | 22086 | 20368 | 0 / 2662 |
| 1:13 | delete_stmt (shop/app.py:147) | yes (agent-4) | 2957 | 4006 | 2273 | 6 / 82 |
| 1:14 | drop_none_check (shop/app.py:116) | yes (agent-7) | 2398 | 3353 | 2240 | 0 / 373 |
| 1:15 | return_none (shop/pricing.py:12) | yes (agent-5) | 2232 | 3313 | 2292 | 30 / 278 |
| 1:16 | delete_stmt (shop/app.py:72) | yes (agent-6) | 2716 | 3640 | 2206 | 85 / 136 |
| 1:17 | delete_stmt (shop/app.py:50) | yes (agent-6) | 4844 | 6205 | 2722 | 7 / 226 |
| 1:18 | return_none (shop/app.py:15) | yes (agent-6) | 1897 | 2846 | 2301 | 99 / 117 |
| 1:19 | delete_stmt (shop/app.py:75) | yes (agent-7) | 2029 | 3532 | 2682 | 0 / 140 |
| 1:20 | delete_stmt (shop/app.py:92) | no | 2063 | 3131 | 2281 | 0 / 331 |
| 1:21 | delete_stmt (shop/app.py:134) | yes (agent-7) | 3236 | 4529 | 2442 | 23 / 351 |
| 1:22 | return_none (shop/app.py:173) | no | 4513 | 23582 | 20290 | 0 / 2728 |
| 1:23 | return_none (shop/pricing.py:11) | yes (agent-4) | 3076 | 16227 | 14456 | 0 / 1952 |
| 1:24 | sql_clause (shop/app.py:30) | yes (agent-2) | 4069 | 5566 | 2769 | 22 / 163 |
| 1:25 | delete_stmt (shop/app.py:74) | yes (agent-2) | 2035 | 3060 | 2172 | 0 / 120 |
| 1:26 | sql_clause (shop/app.py:104) | yes (agent-2) | 3015 | 4171 | 2460 | 91 / 374 |
| 1:27 | delete_stmt (shop/app.py:205) | yes (agent-1) | 3128 | 4174 | 2622 | 34 / 386 |
| 1:28 | delete_stmt (shop/app.py:80) | no | 2230 | 3996 | 2989 | 9 / 409 |
| 1:29 | delete_stmt (shop/app.py:82) | no | 2365 | 3752 | 2765 | 15 / 396 |

- Heal rate: 25/30 (83%)
- Median ms to first candidate: 2902
- Median ms to verified swap: 4174
- Median detect→swap ms: 2622
- Failed requests: 848 of 17348
