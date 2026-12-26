---
title: Checksums, bit rot and scrubbing
group: 8 · Storage & files
order: 178
---
# Checksums, bit rot and scrubbing

## Definition
A checksum (CRC32C, MD5, SHA-256) is a short digest computed from data so later recomputation detects corruption. Bit rot is silent data corruption from media decay, firmware bugs, memory errors, or misdirected writes, where stored bytes change without any error being reported. Scrubbing is the periodic background process that reads stored data, verifies checksums, and repairs corrupted copies from redundancy before failures accumulate beyond repair.

## Intuition
Disks lie by omission: a sector can return wrong bytes with a success status, and solid-state cells leak charge over years. Replication alone does not save you if corruption replicates faithfully or if all copies rot independently and nobody checks. Checksums turn silent corruption into a detectable event; scrubbing ensures detection happens while a good copy still exists to repair from.

## Diagram

```
[Data blocks + checksums] --periodic scrub--> [Verify checksum]
        ^                                            | mismatch
        +---------- repair from replica/parity <-----+
```

## How it works / Formal theory
End-to-end checksums are computed at write time (ideally by the client or storage service), stored separately from the data, and verified on read and during scrubbing. ZFS/Btrfs checksum every block in a Merkle-like tree; S3 stores checksums and validates on PUT/GET when provided; databases use page checksums (Postgres `data_checksums`, InnoDB page checksums). Choice of algorithm: CRC32C is hardware-accelerated and catches burst errors; SHA-256 also resists tampering but costs more CPU — for accidental corruption, CRC-class checksums plus length are usually sufficient, while content addressing uses cryptographic hashes.

```
undetected corruption risk without scrubbing grows with time since last verify
scrub interval << expected time for second copy to corrupt
repair: detect bad copy -> reconstruct from replicas/parity -> rewrite -> re-verify
```

Scrub rate trades I/O load against detection latency: scrubbing 10 PB at 10 GB/s aggregate takes about 12 days; monthly full scrubs are a common target for large fleets. Erasure-coded systems scrub by verifying fragment checksums and parity consistency. Memory errors en route (bit flips in RAM without ECC) can corrupt data before checksumming, which is why ECC memory and checksums computed as close to the source as possible matter.

## Worked example
Hypothetical: a storage fleet holds 20 PB with 3× replication. Measured silent-corruption rate is 1 corrupted block per 10 PB read per month (illustrative). Without scrubbing, corruption is discovered on user reads — or during rebuild after a disk failure, when the surviving copies turn out to be corrupt and data is lost. With monthly scrubbing reading all 60 PB of replicas at an aggregate 25 GB/s, a full pass takes about 28 days, throttled to avoid foreground impact. Each mismatch triggers repair from a verified replica and an alert if a device shows elevated corruption, predicting failure. The scrub budget is explicit: 25 GB/s of background read is the price of knowing the data is intact.

Verification should also cover the restore path: backups and archives are scrubbed or sample-restored on schedule, because corruption in a backup is discovered at the worst possible moment otherwise. Object-lock and immutability protect against deletion and tampering, not against silent media decay, so integrity checking remains necessary even for write-once storage.

## Comparisons & trade-offs

| Mechanism | Detects | Repairs | Cost | Notes |
|---|---|---|---|---|
| Read-time checksum verify | On access | If redundancy exists | CPU per read | Cold data never checked |
| Periodic scrubbing | All data on schedule | Yes, from replicas/parity | Background I/O | The systematic answer |
| Replication alone | No | Copies corruption too | Capacity | Silent rot spreads |
| RAID parity checks | Within array | Yes | Controller load | Misses end-to-end path errors |
| Client-side hash manifest | Anywhere | Re-upload | Client complexity | Strongest, for backups/archives |

## Failure modes & traps
- Checksums stored alongside data on the same failing medium, corrupted together.
- Scrubbing configured but throttled to near-zero, so a pass takes years.
- Repair from an unverified copy, overwriting the last good replica with corrupt data.
- Corruption introduced before checksum computation (bad RAM, buggy client) being faithfully checksummed.
- Alerting on every corrected bit without device-level aggregation, so real failing hardware hides in noise.
- Assuming cloud object storage needs no verification for archival data; provider durability is high, but client-side manifests still catch application-level corruption.

## Interview follow-ups
**Q1: Why is replication not enough against bit rot?** Corruption can replicate, and independent copies rot independently; without checksums you cannot tell which copy is good.
**Q2: How often should you scrub?** Often enough that two copies of the same data are very unlikely to corrupt between passes; monthly full passes are typical at scale, adjusted for media and redundancy.
**Q3: CRC32C vs SHA-256 for storage checksums?** CRC32C for accidental corruption at speed; SHA-256 when tamper resistance or content addressing is required.
**Q4: A scrub finds both replicas corrupt differently. Now what?** Escalate: use parity/backup copies, mark data at risk, investigate device/firmware common causes; this is why scrub interval and redundancy depth matter.

## Cheat sheet
- Checksum at write, store separately, verify on read and by scrubbing.
- Bit rot is silent; detection must be scheduled, not left to user reads.
- Scrub interval ≪ time for a second copy to corrupt; monthly is common.
- Repair only from verified copies; re-verify after rewrite.
- ECC memory and early checksum computation close the pre-checksum gap.
- Aggregate corruption signals per device to predict failures.
