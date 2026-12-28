---
title: Compression: gzip/brotli/zstd trade-offs
group: 2 · Fundamentals
order: 33
---
# Compression: gzip/brotli/zstd trade-offs

> 2.2 Performance concepts · Priority P2

## Definition

Compression encodes data in fewer bytes by exploiting redundancy, trading CPU (and sometimes latency) for bandwidth and storage. **gzip** (DEFLATE) is the universal baseline. **Brotli** compresses text/web assets better at higher CPU cost, designed for HTTP content encoding. **zstd** offers a wide speed/ratio range with very fast decompression, dominant in storage, logs and streaming systems.

## Intuition

Compression is buying bandwidth with CPU. It wins when bytes are expensive (egress fees, mobile links, disk IOPS) and data is redundant (text, JSON, logs — often 5–10x reducible). It loses when data is already compressed (JPEG, video, encrypted payloads — near-zero gain), when payloads are tiny (overhead, dictionary warmup), or when CPU/latency is the scarce resource.

## Diagram

```text
Static assets: build-time brotli (high quality) --> CDN --> browser
Dynamic JSON:  edge gzip/zstd (moderate level) --> client
Logs/events:   zstd batch --> storage (smaller, cheaper retention)
Skip: already-compressed media, tiny payloads, encrypted data.
```

## How it works / Formal theory

Relative characteristics (orders of magnitude, text data):

```text
algorithm  ratio vs gzip   compress speed   decompress speed   typical home
gzip       baseline        moderate         fast               HTTP, files
brotli     often smaller* slow at high q   fast               static web assets
zstd       similar/better  very fast (low levels) very fast   storage, Kafka, logs
lz4        worse ratio     extremely fast   extremely fast     in-memory, caches
```

*Ratio depends on corpus, level and payload; measure on your data.

Level tuning matters more than algorithm choice in many systems: zstd level 1 vs 19 spans fast-streaming to archival; brotli quality 11 is for pre-compressed static assets, quality 4–6 for dynamic responses. Pre-compress static assets at build time (brotli q11) and serve from CDN; compress dynamic API responses at moderate levels or not at all if small.

Where compression applies in a design:

```text
HTTP responses:   gzip/brotli via Accept-Encoding; TLS + compression
                  has side-channel history (CRIME) - modern stacks mitigate
Storage/logs:     zstd segments; ratio directly cuts storage bill
Kafka/messages:   batch compression (producer) - bigger batches, better ratio
Database pages:   transparent compression trades CPU for IOPS/cache density
Backups/archives: high levels, CPU spent once, stored long
```

Latency accounting: compressing 100 KB JSON at a hypothetical 100 MB/s costs 1 ms CPU; sending uncompressed over a 10 Mbps mobile link costs 80 ms vs 16 ms at 5x ratio. On a 10 Gbps datacentre link the same transfer is 0.08 ms — compression there is about cost/CPU balance, not latency. Small payloads (<~1 KB) often expand or gain nothing after framing; set a minimum size threshold.

Dictionary compression (zstd dictionaries, shared brotli dictionaries) helps many small similar messages (JSON events) by pre-seeding redundancy.

## Worked example (hypothetical)

Hypothetical API: 20k QPS, JSON responses averaging 30 KB, egress-priced.

```text
uncompressed egress: 20k x 30 KB = 600 MB/s = 4.8 Gbps
gzip (~6x on JSON):  ~100 MB/s = 0.8 Gbps; CPU at hypothetical
                     50 MB/s/core compress -> 12 cores fleet-wide
brotli q5 (~7x):     ~86 MB/s; more CPU per byte than gzip
zstd level 3 (~6x):  ~100 MB/s; less CPU than gzip
```

Decision: zstd or gzip at edge for dynamic responses (CPU-cheap), brotli pre-compressed for static JS/CSS bundles (build-time CPU, best ratio, CDN-cached), no compression for already-compressed media or responses under 1 KB. Storage side: logs at 2 TB/day raw compress ~8x with zstd to 250 GB/day, cutting retention cost proportionally.

```text
static assets: build-time brotli q11 -> CDN -> browser
dynamic JSON:  edge zstd/gzip (size threshold 1 KB) -> client
logs/events:   zstd batch compression -> storage (8x smaller)
media:         already compressed -> serve as-is
```

## Comparisons & trade-offs

| Choice | Ratio | CPU | Use |
|---|---|---|---|
| gzip | Good | Moderate | Universal HTTP fallback |
| brotli high-q | Best for text | High compress, fast decompress | Pre-compressed static assets |
| zstd low level | Good | Low both ways | Streaming, storage, RPC |
| lz4 | Modest | Minimal | Latency-critical, in-memory |
| None | 1x | Zero | Media, encrypted, tiny payloads |

## Failure modes & traps

- **Compressing compressed data**: JPEG/video/zip gain ~0%, burn CPU, sometimes grow.
- **High brotli quality on dynamic responses**: CPU saturation for marginal ratio.
- **Compression + TLS secrets**: length side-channels (CRIME/BREACH class); avoid compressing responses mixing secrets with attacker input.
- **No size threshold**: tiny responses pay framing/CPU for nothing.
- **Forgetting decompression bombs**: cap decompressed size on untrusted input.

## Interview follow-ups

**Q: gzip vs brotli for an API?**
A: Brotli better ratio, more CPU; dynamic APIs often gzip/zstd at edge, brotli for static assets.

**Q: Why zstd in Kafka/storage?**
A: Fast both ways, good ratio, tunable levels, dictionary support.

**Q: When does compression hurt latency?**
A: Fast links, small payloads, CPU-saturated tiers — transfer saving below CPU cost.

**Q: Compress before or after encryption?**
A: Before — encrypted data is incompressible. Mind side-channel caveats with secrets.

**Q: Ratio expectations?**
A: Text/JSON/logs 5–10x; binaries modest; media/encrypted ~1x. State per data type.

## Deeper mechanics

Compression at the database and storage-engine layer follows the same economics with different constants. Columnar stores compress each column with encodings matched to its type — dictionary for low-cardinality strings, delta for timestamps, frame-of-reference for integers — achieving ratios general-purpose codecs cannot on structured data. LSM-tree stores compress SSTable blocks, trading CPU during compaction and reads for smaller footprint and better cache density; block size tuning balances ratio against random-read amplification, since reading one record decompresses its whole block. Network protocols between services increasingly negotiate compression per message with size thresholds, and dictionary-based schemes shine for fleets of similar small RPC payloads. The interview pattern is consistent: identify redundancy, price bytes against CPU at the relevant link or disk, choose algorithm and level accordingly, and exclude incompressible data. Candidates who quote a single ratio for all data, or compress everything by default, reveal they have not measured either side of the trade.

## Deep dive — derivations, edge cases and decision rules

Compression is an exchange rate between CPU seconds and bytes, so the governing inequality compares transfer time saved against codec time spent. For payload $S$, ratio $r$ (compressed size $S/r$), link bandwidth $B$, and compress/decompress throughputs $v_c$ and $v_d$, end-to-end latency improves only when

$$\frac{S}{v_c}+\frac{S}{rB}+\frac{S}{v_d} < \frac{S}{B} \quad\Longleftrightarrow\quad \frac{1}{v_c}+\frac{1}{v_d} < \frac{1-1/r}{B}$$

On a 10 Mbps mobile link ($B=1.25$ MB/s) with $r=6$, the right side is enormous and almost any codec wins; on a 25 Gbps datacentre link ($B\approx3$ GB/s) the inequality fails for gzip-class speeds, and compression there is justified only by egress pricing, storage cost, or cache density, never by latency. Ratio itself is bounded by entropy: text and JSON carry redundancy from repeated keys and skewed byte distributions, which LZ77 match-finding plus Huffman or ANS entropy coding exploits, whereas encrypted or already-compressed bytes are near-uniform, so $r\approx1$ and framing can make output larger. Brotli's static dictionary of common web strings and larger window raise $r$ on HTML/CSS/JS; zstd's tunable levels and trained dictionaries raise $r$ on small similar messages where a cold window otherwise finds no matches; both decompress fast because decoding is mostly table lookups and copies.

**Second worked example (hypothetical).** An API serves 8,000 QPS of 12 KB JSON. Uncompressed egress is $8{,}000\times12\text{ KB}=96$ MB/s $\approx768$ Mbps. Sensitivity across codecs, all hypothetical: gzip $r=5.5$ gives 140 Mbps at 60 MB/s/core compress throughput, needing $96/60=1.6$ cores; brotli quality 5, $r=6.5$, gives 118 Mbps but at 15 MB/s/core needs 6.4 cores; zstd level 3, $r=5.8$, gives 132 Mbps at 250 MB/s/core, needing 0.4 cores. If payloads shrink to 800 B, ratio falls toward $r\approx2$ from framing and dictionary warmup, egress saving drops below 400 Mbps while per-request CPU overhead stays, and a 1 KB threshold wins. If the same responses move inside one datacentre on 25 Gbps links, none of these latencies matter and the cheapest CPU option, or none, is correct.

Edge cases: compressing after encryption yields $r\approx1$; compressing responses that mix secrets with attacker-controlled input leaks secret length through ciphertext size (the CRIME/BREACH class), so such responses need padding, separation, or no compression. Decompression bombs expand small inputs by orders of magnitude, requiring caps on decompressed size and streaming decode. Batch compression in message systems improves ratio with batch size but adds linger latency; per-message compression of tiny events can expand them. Level selection is asymmetric: brotli quality 11 may be a hundred times slower to compress than quality 5 for a few percent ratio, which is rational only when compression happens once at build time and decompression happens millions of times from a CDN.

Decision rules: pre-compress static assets with brotli at high quality; compress dynamic text above about 1 KB with zstd low levels or gzip at the edge; use zstd with dictionaries for fleets of small similar messages and for logs/storage where ratio prices retention; skip media, archives and encrypted payloads; always state ratio, CPU cores and link speed together, and benchmark on production payloads because corpus, level and size move every constant.

Measurement discipline separates credible answers from folklore: benchmark ratio and throughput on representative production payloads, including the long tail of large responses, and report CPU cost per gigabyte alongside bytes saved. Content negotiation must handle clients that advertise brotli but mishandle it through intermediaries, and caches must key variants on the encoding header or they will serve brotli bytes to gzip-only clients. Streaming compression with periodic flush points trades ratio for latency in server-sent events and log shipping, and should be tuned explicitly.

### Sources

- Zstandard official site and format documentation: https://facebook.github.io/zstd/
- Brotli compressed data format, RFC 7932: https://www.rfc-editor.org/rfc/rfc7932

## Cheat sheet

- Compression buys bandwidth/storage with CPU; text 5–10x, media ~1x.
- Static assets: brotli pre-compressed. Dynamic: gzip/zstd moderate level.
- zstd: fast decompression, level range, dictionaries for small messages.
- Threshold ~1 KB; never compress encrypted/already-compressed data.
- Account CPU cores in the design, not just bytes saved.
