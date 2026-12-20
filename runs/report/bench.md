# Benchmark — n=30 per model, seed=1

Time to verified swap is measured from the start of the break (inject); detect→swap subtracts detection time.

## Model `nexus`

| incident | bug | healed | ms to first candidate | ms to verified swap | detect→swap ms | failed / total |
|---|---|---|---|---|---|---|
| 1:0 | status_code (shop/app.py:115) | yes (agent-2) | 6670 | 13214 | 9780 | 1 / 442 |
| 1:1 | swap_arith (shop/pricing.py:2) | yes (agent-7) | 5137 | 10541 | 6805 | 0 / 358 |
| 1:2 | return_none (shop/app.py:139) | yes (agent-4) | 5362 | 10033 | 6205 | 2 / 320 |
| 1:3 | delete_stmt (shop/app.py:73) | no | 4786 | 23026 | 19935 | 392 / 456 |
| 1:4 | delete_stmt (shop/app.py:135) | yes (agent-1) | 18377 | 23507 | 7143 | 17 / 17 |
| 1:5 | delete_stmt (shop/app.py:84) | yes (agent-5) | 5846 | 10608 | 7199 | 19 / 481 |
| 1:6 | swap_arith (shop/pricing.py:11) | yes (agent-6) | 7121 | 15225 | 9723 | 0 / 499 |
| 1:7 | delete_stmt (shop/app.py:198) | yes (agent-5) | 8073 | 14043 | 8536 | 53 / 458 |
| 1:8 | delete_stmt (shop/app.py:13) | yes (agent-5) | 7380 | 12633 | 7396 | 12 / 12 |
| 1:9 | return_none (shop/app.py:85) | yes (agent-8) | 13429 | 29913 | 18657 | 1 / 886 |
| 1:10 | off_by_one (shop/app.py:113) | yes (agent-2) | 4837 | 9407 | 6249 | 2 / 413 |
| 1:11 | return_none (shop/pricing.py:2) | yes (agent-5) | 10330 | 14874 | 6917 | 43 / 130 |
| 1:12 | swap_arith (shop/app.py:49) | yes (agent-4) | 7860 | 13536 | 7686 | 0 / 356 |
| 1:13 | delete_stmt (shop/app.py:147) | yes (agent-5) | 8421 | 13587 | 7604 | 9 / 103 |
| 1:14 | drop_none_check (shop/app.py:116) | yes (agent-7) | 5921 | 12215 | 8453 | 0 / 300 |
| 1:15 | return_none (shop/pricing.py:12) | yes (agent-3) | 10868 | 14460 | 5818 | 13 / 85 |
| 1:16 | delete_stmt (shop/app.py:72) | yes (agent-5) | 6033 | 10263 | 6307 | 121 / 144 |
| 1:17 | delete_stmt (shop/app.py:50) | yes (agent-1) | 15994 | 21058 | 6729 | 11 / 132 |
| 1:18 | return_none (shop/app.py:15) | yes (agent-3) | 6809 | 10869 | 6101 | 12 / 12 |
| 1:19 | delete_stmt (shop/app.py:75) | yes (agent-3) | 4435 | 8812 | 6482 | 0 / 156 |
| 1:20 | delete_stmt (shop/app.py:92) | yes (agent-8) | 3624 | 8599 | 6533 | 0 / 423 |
| 1:21 | delete_stmt (shop/app.py:134) | yes (agent-5) | 8572 | 13669 | 6845 | 26 / 380 |
| 1:22 | return_none (shop/app.py:173) | no | 5145 | 20908 | 17341 | 0 / 1012 |
| 1:23 | return_none (shop/pricing.py:11) | yes (agent-1) | 7272 | 11293 | 5827 | 47 / 295 |
| 1:24 | sql_clause (shop/app.py:30) | yes (agent-6) | 16728 | 21953 | 7013 | 39 / 122 |
| 1:25 | delete_stmt (shop/app.py:74) | yes (agent-4) | 5182 | 10514 | 6945 | 0 / 114 |
| 1:26 | sql_clause (shop/app.py:104) | yes (agent-3) | 9378 | 15214 | 8087 | 89 / 361 |
| 1:27 | delete_stmt (shop/app.py:205) | yes (agent-7) | 12876 | 19649 | 8733 | 45 / 477 |
| 1:28 | delete_stmt (shop/app.py:80) | yes (agent-6) | 7009 | 12749 | 7567 | 13 / 388 |
| 1:29 | delete_stmt (shop/app.py:82) | yes (agent-4) | 6394 | 12536 | 7904 | 8 / 384 |

- Heal rate: 28/30 (93%)
- Median ms to first candidate: 7196
- Median ms to verified swap: 12982
- Median detect→swap ms: 7078
- Failed requests: 975 of 9716

## Model `firerouter`

| incident | bug | healed | ms to first candidate | ms to verified swap | detect→swap ms | failed / total |
|---|---|---|---|---|---|---|
| 1:0 | status_code (shop/app.py:115) | yes (agent-2) | 6455 | 11394 | 6768 | 0 / 373 |
| 1:1 | swap_arith (shop/pricing.py:2) | yes (agent-2) | 6368 | 12674 | 8497 | 2 / 378 |
| 1:2 | return_none (shop/app.py:139) | yes (agent-4) | 6306 | 11271 | 7025 | 1 / 343 |
| 1:3 | delete_stmt (shop/app.py:73) | yes (agent-7) | 5428 | 10671 | 7376 | 116 / 141 |
| 1:4 | sql_clause (shop/app.py:60) | yes (agent-2) | 10301 | 15692 | 7893 | 143 / 388 |
| 1:5 | delete_stmt (shop/app.py:84) | yes (agent-2) | 6591 | 12144 | 7949 | 18 / 410 |
| 1:6 | swap_arith (shop/pricing.py:11) | yes (agent-2) | 8441 | 13745 | 7328 | 0 / 412 |
| 1:7 | delete_stmt (shop/app.py:198) | yes (agent-5) | 9442 | 15899 | 8587 | 60 / 476 |
| 1:8 | delete_stmt (shop/app.py:13) | yes (agent-4) | 7228 | 12785 | 7646 | 15 / 19 |
| 1:9 | return_none (shop/app.py:85) | yes (agent-8) | 14757 | 20389 | 7609 | 0 / 431 |
| 1:10 | off_by_one (shop/app.py:113) | yes (agent-5) | 8300 | 13401 | 7267 | 0 / 383 |
| 1:11 | return_none (shop/pricing.py:2) | yes (agent-6) | 11263 | 15496 | 6433 | 25 / 107 |
| 1:12 | swap_arith (shop/app.py:49) | yes (agent-1) | 7441 | 12612 | 7196 | 2 / 367 |
| 1:13 | delete_stmt (shop/app.py:147) | yes (agent-6) | 8670 | 13705 | 7048 | 10 / 121 |
| 1:14 | drop_none_check (shop/app.py:116) | yes (agent-6) | 6167 | 9887 | 6017 | 0 / 348 |
| 1:15 | return_none (shop/pricing.py:12) | yes (agent-1) | 10616 | 15226 | 6366 | 7 / 158 |
| 1:16 | delete_stmt (shop/app.py:72) | yes (agent-2) | 8582 | 14004 | 7596 | 135 / 146 |
| 1:17 | delete_stmt (shop/app.py:50) | yes (agent-1) | 13645 | 19170 | 7546 | 7 / 163 |
| 1:18 | return_none (shop/app.py:15) | yes (agent-6) | 8118 | 13109 | 7722 | 13 / 14 |
| 1:19 | delete_stmt (shop/app.py:75) | yes (agent-6) | 6376 | 11583 | 7239 | 0 / 132 |
| 1:20 | delete_stmt (shop/app.py:92) | yes (agent-5) | 5869 | 11563 | 7620 | 1 / 421 |
| 1:21 | delete_stmt (shop/app.py:134) | yes (agent-6) | 9877 | 15410 | 7793 | 27 / 372 |
| 1:22 | return_none (shop/app.py:173) | yes (agent-8) | 7153 | 12632 | 7493 | 0 / 559 |
| 1:23 | return_none (shop/pricing.py:11) | yes (agent-7) | 8162 | 14281 | 8292 | 31 / 157 |
| 1:24 | sql_clause (shop/app.py:30) | yes (agent-2) | 16404 | 22078 | 7909 | 19 / 101 |
| 1:25 | delete_stmt (shop/app.py:74) | yes (agent-4) | 5839 | 12188 | 8418 | 1 / 153 |
| 1:26 | sql_clause (shop/app.py:104) | yes (agent-7) | 8183 | 13833 | 7788 | 80 / 320 |
| 1:27 | delete_stmt (shop/app.py:205) | yes (agent-5) | 9330 | 15591 | 8927 | 30 / 435 |
| 1:28 | delete_stmt (shop/app.py:80) | yes (agent-4) | 6783 | 13021 | 8656 | 21 / 419 |
| 1:29 | delete_stmt (shop/app.py:82) | no | 6340 | 25082 | 20721 | 33 / 1115 |

- Heal rate: 29/30 (97%)
- Median ms to first candidate: 8162
- Median ms to verified swap: 13401
- Median detect→swap ms: 7609
- Failed requests: 797 of 9362
