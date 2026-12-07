# Benchmark results

Produced with `pysgras benchmark` (see `docs/benchmarks.md`). Timings and granule ids only.

| file | run | notes |
|---|---|---|
| `home_2026-11-28.csv` | 2026-11-28 22:08-00:11 UTC+3, home network, RTT 74.5 ms | local, query and remote read rows valid. The download and DDM rows are superseded: one long-lived SFTP session, and the DDM rows read 0 DDMs. |
| `home_2026-11-29_dl_ddm.csv` | 2026-11-29 00:24-00:43 UTC+3, same network | download and DDM with a fresh session per run, first k DDMs |
| `home_2026-12-02.csv` | 2026-12-02 01:28-01:55 UTC+3, home network, RTT 74.8 ms, version 0.4.0 | reduced run for the paper table: HG1 2026-08-01 H06 only, boxes of 10 and 40 degrees and the globe, all cases; download at 3.75 MB/s |

Remote read time is close to 0.27 s per SFTP request (0.21 to 0.32 s over the 20 remote reads),
so request counts and MB read are the network-independent measures. Download throughput varied
from 0.27 to 3.1 MB/s over the evening of 2026-11-28 (server or path load).

In the run of 2026-12-02 a request took 0.17 s (0.16 to 0.18 s over the six remote reads) and the download ran
at 3.75 MB/s. Requests and MB read of the 10 and 40 degree boxes are the same as on 2026-11-28 (621 and 96,
769 and 273 requests); the global read needs 2820 requests (2808 before). Reading in place moves about 0.75 MB/s
at this request time, whatever the line speed: with a fast line the download of the whole metadata file (133 s)
is faster than a global read in place (496 s) and close to a box read without the track index (104 to 127 s);
with the track index the box reads take 18 and 46 s and move 2.5 and 7.2 % of the file.
