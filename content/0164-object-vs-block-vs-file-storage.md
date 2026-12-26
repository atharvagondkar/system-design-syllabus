---
title: Object vs block vs file storage
group: 8 · Storage & files
order: 164
---
# Object vs block vs file storage

## Definition
Block storage presents a raw volume of fixed-size blocks that a host formats with a filesystem (AWS EBS, Azure Managed Disks, GCP Persistent Disk). File storage presents a shared hierarchical filesystem with directories, permissions, and POSIX-like semantics over a network protocol (NFS, SMB; AWS EFS, Azure Files). Object storage stores whole objects under flat keys in buckets, accessed over HTTP APIs with metadata, no partial in-place updates (S3, GCS, Azure Blob).

## Intuition
Block storage is a hard drive over the network: one machine owns it, latency is lowest, and you manage the filesystem. File storage is a shared network drive: many machines see the same folders, but coordination semantics cost performance. Object storage is a warehouse of labelled boxes: you hand over a complete box and retrieve it whole by label; it scales to exabytes and is cheap, but you cannot reach in and change one item inside the box.

## Diagram

```
Block:  [Host FS] --> [Volume: fixed blocks]        (one host, low latency)
File:   [Many hosts] --> [Shared FS: dirs/POSIX]    (shared namespace)
Object: [Clients] --> [HTTP API: PUT/GET by key]    (flat, whole-object)
```

## How it works / Formal theory
The differences follow from the unit of access and who manages metadata. Block: the host filesystem owns metadata; the service guarantees durable blocks, typically single-attach (multi-attach exists with caveats), latency sub-millisecond to a few ms, IOPS provisioned (gp3 baseline 3,000 IOPS, io2 up to 256,000). File: the service owns metadata and locking; consistency is close-to-open or stronger depending on protocol; throughput scales with size or provisioned modes; metadata operations (stat, list) are the usual bottleneck. Object: flat keyspace, prefix-based listing, strong read-after-write consistency on S3/GCS/Azure Blob today, objects from bytes to 5 TB (S3 single PUT 5 GB, multipart to 5 TB), per-request pricing, and durability engineered to 11 nines by erasure coding across facilities.

```
cost shape: block ~ $/GB-month + provisioned IOPS
            file  ~ $/GB-month (higher) + throughput
            object~ $/GB-month (lowest) + per-request + egress
```

Databases want block (random small writes, fsync semantics). Shared application content, home directories, and legacy apps expecting paths want file. Backups, media, data lakes, static assets, and anything accessed by key over HTTP want object. Latency ordering is block < file < object for small operations; throughput at scale reverses for large sequential reads via parallelism.

## Worked example
Hypothetical: a service stores 40 TB of user uploads, reads each file a few times in the first week, then rarely. On block volumes at a hypothetical $0.08/GB-month, storage alone is about $3,280/month and you operate filesystems and replication yourself. On object storage at $0.023/GB-month it is about $920/month, with lifecycle rules moving cold data to infrequent-access tiers at roughly half that. The database beside it, 2 TB with 20,000 random IOPS, belongs on block storage regardless of the per-GB price, because object storage cannot serve 8 KB random writes with fsync latency. A shared config/content directory mounted by 50 app servers belongs on file storage despite higher $/GB, because the alternative — syncing files to each host — is an operational liability.

## Comparisons & trade-offs

| Aspect | Block | File | Object |
|---|---|---|---|
| Access unit | 4 KB blocks, random | Files/directories, POSIX | Whole objects by key, HTTP |
| Sharing | Usually one host | Many hosts, locking | Unlimited readers via API/CDN |
| Latency | Lowest (sub-ms–ms) | Low-ms, metadata-bound | Tens of ms first byte |
| Scale | TB per volume | TB–PB per filesystem | Exabytes per bucket |
| Updates | In-place byte writes | In-place file writes | Replace whole object (or multipart) |
| Cost/GB | Medium + IOPS | Highest | Lowest + requests/egress |
| Fits | Databases, boot volumes | Shared content, legacy apps | Media, backups, lakes, static |

## Failure modes & traps
- Running a database on object storage directly (without a storage engine designed for it) and discovering no random-write or fsync semantics.
- Treating S3 prefixes as directories for performance or rename semantics: rename is copy+delete, listing is eventually consistent in some edge cases historically, and hot prefixes once throttled.
- File storage metadata storms: millions of tiny files and directory listings collapse throughput long before bandwidth limits.
- Block volume snapshots mistaken for backups with retention and cross-region copies configured.
- Ignoring per-request and egress pricing on object storage for chatty small-object workloads.
- Multi-attach block volumes without a cluster filesystem corrupting data.

## Interview follow-ups
**Q1: Where do you store 100 million user photos?** Object storage plus CDN; metadata in a database. Block/file cannot scale or serve HTTP delivery economically.
**Q2: Why not put everything on file storage for simplicity?** Cost per GB, metadata bottlenecks, and weaker scale; and databases still prefer block semantics.
**Q3: An app needs shared POSIX access and strong consistency. Options?** Managed NFS (EFS/FSx, Azure Files, Filestore) accepting metadata limits, or redesign to object storage with a metadata service.
**Q4: How does object storage achieve 11 nines durability?** Erasure coding/replication across devices and facilities with continuous repair; durability is about not losing objects, distinct from availability.

## Cheat sheet
- Block = network hard drive, one host, lowest latency, databases.
- File = shared filesystem, POSIX, metadata-bound, legacy/shared content.
- Object = flat keys, HTTP, whole-object writes, cheapest at scale, media/backups/lakes.
- S3: 5 GB single PUT, 5 TB multipart max, strong read-after-write.
- Price all three dimensions: capacity, operations/IOPS, egress.
- Rename in object storage is copy + delete; prefixes are not folders.
