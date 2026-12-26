---
title: Signed URLs and access-controlled media
group: 11 · Security & privacy
order: 231
---
# Signed URLs and access-controlled media

## Definition
A signed URL is a URL carrying a cryptographic signature (typically HMAC or an asymmetric signature over the path, expiry, and constraints) that grants whoever holds it time-limited access to a specific resource, usually an object in storage such as S3, GCS, or Azure Blob. The storage service verifies the signature and expiry itself, so application servers need not proxy the bytes. It is a bearer capability: possession is authorisation. Access-controlled media is the broader design problem — delivering private images, video, and documents only to entitled users, at CDN scale, without leaking permanent public links.

## Intuition
Emailing someone a house key that melts in 15 minutes. You do not check their identity at the door; you check the key is genuine and unexpired. That is exactly the strength and the weakness: signed URLs scale beautifully because verification is stateless and happens at the edge/storage layer, but anyone the link is forwarded to — or who finds it in logs, browser history, or a referrer header — can use it until expiry. Design therefore revolves around short lifetimes, narrow scope, and keeping the URL out of places it leaks.

## Diagram

```
[App: authorise] --> [Signed URL: expiry + signature] --> [Client]
[Client] --signed URL--> [CDN / object storage] --> [Media bytes]
```

## How it works / Formal theory
**Mechanics.** The application first authenticates the user and checks entitlement, then signs a canonical string. For S3 presigned URLs (SigV4) the signature covers method, bucket/key, expiry, and signed headers; GCS V4 signed URLs and Azure SAS tokens are analogous, with Azure additionally supporting stored access policies for revocation. Constraints to bind into the signature where supported: HTTP method (GET vs PUT), expiry (minutes for downloads, not days), content-type and content-length for uploads, response content-disposition (force download filename), and sometimes source IP range. Uploads via presigned PUT/POST keep large bytes off app servers; validate afterwards (size, type sniffing, malware scan) before marking the object usable, because the signature authorised an upload, not its safety.

**Media delivery patterns.** (1) Direct signed object URL: simplest, but bypasses CDN caching benefits if each URL differs — the cache key must exclude the signature query string, or every user fragments the cache. (2) CDN signed cookies / signed URLs (CloudFront signed cookies, Cloudflare tokens, Akamai EdgeAuth): one cookie authorises a path prefix for a session, ideal for HLS/DASH video where a manifest references hundreds of segments — signing each segment URL is possible but bloats manifests and breaks shared caching. (3) Token-auth at the edge with a shared secret/JWT verified by CDN workers. (4) Proxy through the app: full control and instant revocation, but bandwidth and connection costs land on your tier — reserved for small, highly sensitive files.

**Key management and revocation.** Signing keys live in KMS/secret manager, rotated on schedule with overlap so in-flight URLs keep working until expiry. Pure signed URLs cannot be individually revoked before expiry; mitigations are short TTLs, rotating the key (revokes everything — a blunt instrument), versioned object keys (move/delete the object), or a denylist checked at the edge for high-value leaks. Clock skew: allow small leeway, and remember expiry is evaluated by the storage/CDN clock.

**Leakage hygiene.** Never log full signed URLs; redact query strings in access logs and analytics. Set `Referrer-Policy: no-referrer` on pages embedding them, avoid putting them in emails that get forwarded (link to an authenticated page that mints a fresh URL instead), and prefer POST-based download initiation so URLs do not sit in browser history.

## Worked example
Hypothetical: a course platform serves 50,000 concurrent viewers of paid video, average bitrate 4 Mbps. Aggregate egress is 200 Gbps — impossible through app servers, routine for a CDN. Design: after entitlement check, the app sets a CloudFront-style signed cookie scoped to `/courses/{id}/*` expiring in 4 hours (a viewing session), so manifests and segments share cache entries across viewers; expect >95% cache hit ratio for popular lessons since segment objects are identical for everyone. Downloads of worksheets use 10-minute presigned GET URLs minted per click. Uploads of assignments use presigned PUT with content-length-range 1 byte–50 MB and content-type pinned, then a post-upload scanner promotes the object from a quarantine bucket. If a signed cookie leaks, blast radius is one course for up to 4 hours; key rotation is reserved for systemic leaks. Cost check: CDN egress dominates; signing itself is a few HMACs per session, negligible.

## Comparisons & trade-offs
| Pattern | Revocation | Cache efficiency | Best for | Main risk |
|---|---|---|---|---|
| Presigned object URL | None until expiry | Poor unless signature excluded from cache key | One-off download/upload | Forwarding, log leakage |
| CDN signed cookie | Key rotation only | Excellent; shared segments | Video, many assets per session | Broader path scope if misconfigured |
| Edge JWT verification | Denylist possible | Excellent | Fine-grained per-user rules | Edge code complexity |
| App proxy streaming | Instant, per-request | None at CDN | Small sensitive files | Bandwidth/CPU on app tier |
| Public URL + obscure key | Delete object | Excellent | Truly public content | Security through obscurity; enumeration/scraping |

## Failure modes & traps
- **Long expiries** (days/weeks) turning a capability link into a permanent public URL once forwarded or indexed.
- **Signing before authorising**: minting URLs for any authenticated user without checking entitlement to that specific object.
- **Wildcard scope** in signed cookies (`/*`) so one leak exposes the whole catalogue.
- **Logging full URLs** in access logs, error trackers, and analytics, then breaching via log access.
- **Trusting uploaded content** because the upload was signed; still sniff type, scan, and serve with safe content-disposition from a separate domain to avoid stored XSS via SVG/HTML.
- **Cache-key including the signature**, destroying hit ratio and multiplying origin egress cost.
- **Forgetting method binding**, so a GET URL pattern is reused where PUT/DELETE becomes possible.

## Interview follow-ups
**Q: Signed URL vs signed cookie for video?** A: Cookie. HLS/DASH fetches a manifest plus hundreds of segments; a path-scoped signed cookie authorises all of them and preserves shared CDN caching, whereas per-segment URLs bloat manifests and fragment cache keys.

**Q: How do you revoke a leaked signed URL immediately?** A: Pure presigned URLs cannot be individually revoked. Options in escalating blast radius: delete/move the object, add an edge denylist entry for that key/token ID, or rotate the signing key invalidating all outstanding URLs. Short TTLs keep this rare.

**Q: Is a signed URL authentication?** A: No — it is a bearer capability issued after authentication and authorisation. Anyone holding it is authorised until expiry, so treat it like a password in logs, referrers, and email.

**Q: How do presigned uploads stay safe?** A: Bind method, key, content-type, and size range into the signature; land in a quarantine bucket; scan and sniff type; only then promote. Serve user content from a separate domain with content-disposition controls.

**Q: What breaks with very short expiries?** A: Slow downloads and clock skew: a URL valid at click time may expire mid-transfer on some stores, and mobile clock drift causes false rejections. Use minutes-scale TTLs and mint on click, not on page render.

## Cheat sheet
- Bearer capability: authenticate + authorise first, then sign method, key, expiry, and constraints.
- Downloads: minutes-scale TTL, mint on click; video: path-scoped CDN signed cookie for segment caching.
- Exclude signature from CDN cache key or hit ratio collapses.
- No per-URL revocation: short TTL, object move, edge denylist, or key rotation.
- Redact query strings in logs; no-referrer; quarantine-scan presigned uploads; separate content domain.
