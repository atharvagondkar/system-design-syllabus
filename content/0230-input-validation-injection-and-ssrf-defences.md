---
title: Input validation, injection and SSRF defences
group: 11 · Security & privacy
order: 230
---
# Input validation, injection and SSRF defences

## Definition
Input validation is checking that data crossing a trust boundary conforms to an expected type, length, range, format, and business rule before it is used. Injection is the failure mode where untrusted data is interpreted as code or query structure — SQL injection, command injection, LDAP/XPath injection, template injection, and cross-site scripting (XSS) in the browser. SSRF (server-side request forgery) is tricking a server into making requests to attacker-chosen destinations, typically internal metadata endpoints or private services, using its network position and credentials. All three share one root cause: data and control are mixed, or the server's authority is lent to unvalidated input.

## Intuition
Treat every input as hostile until it has been parsed into a typed value you constructed. The safe pattern is never 'clean the dangerous characters out of a string'; it is 'keep data in the data channel'. A parameterised query sends SQL structure and values separately, so a value containing `' OR 1=1 --` is compared as a literal string. Likewise, an SSRF defence does not blacklist the word 'localhost'; it decides which destinations the server is allowed to contact at all, then enforces that at connection time.

## Diagram

```
[User input] --> [Validate + parameterised queries] --> [DB]
             --> [Output encoding + CSP] -----------> [Browser]
             --> [SSRF guard: allowlist, block private IPs]
```

## How it works / Formal theory
**Validation layers.** (1) Syntactic: type, length caps, charset, numeric ranges, enum membership, strict date/UUID parsing. Reject rather than repair where possible. (2) Semantic/business: quantity > 0, end date after start date, referenced account belongs to the caller. (3) Authorisation: validation never substitutes for checking the caller may act on that object (IDOR/BOLA). Validate on the server even if the client validates; use allowlists (known-good shapes) over denylists (known-bad patterns), because encodings — URL-encoding, Unicode homoglyphs, double-encoding, null bytes — defeat pattern lists.

**Injection defences by sink.** SQL/NoSQL: parameterised queries/prepared statements everywhere, including `ORDER BY` via an allowlist of column names since identifiers cannot be bound parameters; least-privilege DB accounts so injection cannot drop tables or read other schemas. OS commands: avoid shells; use exec-with-argument-array APIs and allowlisted flags. HTML/XSS: context-aware output encoding (HTML body vs attribute vs JS vs URL contexts differ), framework auto-escaping left on, a Content-Security-Policy as defence in depth, and sanitise rich text with a parser-based sanitiser (DOMPurify-style), never regex. Deserialisation: never unpickle/unmarshal untrusted bytes into objects; use data-only formats (JSON with schema) — Java/PHP/Python native deserialisation of attacker bytes is remote code execution by design.

**SSRF defences.** The classic target is the cloud metadata service at 169.254.169.254 (and fd00:ec2::254), which historically returned IAM credentials to any local process; IMDSv2's token-plus-TTL design exists largely to blunt this. Defence in depth: allowlist schemes (https only) and destination hosts where the feature permits; resolve DNS yourself, reject private/loopback/link-local/reserved ranges (10/8, 172.16/12, 192.168/16, 127/8, 169.254/16, ::1, fc00::/7), then connect to the validated IP with correct Host/SNI to prevent DNS rebinding (TOCTOU between check and connect); disable or re-validate redirects (a public URL 302-ing to 169.254.169.254 is the standard bypass); set tight timeouts and response-size caps; run fetchers in a network segment with no route to internal services and no cloud credentials. URL parsers disagree (0x7f.0.0.1, 2130706433, userinfo `http://expected@evil/`), so parse with one strict parser and validate the parsed host, not the raw string.

Size and shape limits are also availability controls: cap body size, JSON depth/array length, decompression ratio (zip bombs), and regex complexity (ReDoS via catastrophic backtracking on nested quantifiers).

## Worked example
Hypothetical: a link-preview feature fetches user-supplied URLs, 2 million/day. Requirements: p95 fetch under 2 s, no internal access. Design: accept only https; parse and extract host; resolve via a dedicated resolver; reject if any A/AAAA record is in a private/reserved range; pin the validated IP for the connection while sending the original Host and TLS SNI; follow at most 3 redirects, re-running the full check per hop; 3 s timeout, 2 MB response cap, content-type allowlist (text/html, image/*); run in an egress-only subnet whose security group denies RFC1918 destinations and which holds no IAM role. Attack test suite includes 169.254.169.254 in decimal/hex/octal forms, DNS names that rebind between lookups, redirect-to-private, and URLs with embedded credentials — each must fail closed. Expected legitimate breakage: previews of intranet links stop working, which is the intended security property, stated in the product copy.

## Comparisons & trade-offs
| Defence | Stops | Does not stop | Notes |
|---|---|---|---|
| Parameterised queries | SQL injection | Authorisation flaws, XSS | Identifiers (table/column) still need allowlists |
| Output encoding + CSP | XSS execution | SQLi, SSRF | Encoding must match output context |
| Allowlist validation | Malformed/oversized input | Valid-shaped malicious values | Reject, don't silently mutate |
| SSRF host allowlist | Most SSRF | Compromise of an allowlisted host | Best when destinations are known |
| IP-range check + pinning | Private/metadata SSRF, rebinding | SSRF to public attacker hosts | Must re-check redirects |
| WAF rules | Known attack strings | Novel encodings, logic abuse | Defence in depth, never the primary control |

## Failure modes & traps
- **Blacklist sanitising** ('strip quotes and semicolons') — bypassed by encoding and second-order injection where stored data later enters a query.
- **Validating only on the client**, or trusting hidden form fields, headers like `X-Forwarded-For`, and JWT claims without signature checks.
- **Checking the URL string instead of the resolved IP**, missing DNS rebinding and redirect-to-internal.
- **String-concatenating 'safe' internal values** into queries; today's enum becomes tomorrow's user input.
- **Verbose errors** returning SQL fragments, stack traces, or internal hostnames that map the system for the attacker.
- **Unbounded parsers**: XML external entities (XXE), YAML custom tags, huge JSON depth, decompression bombs.
- **Confusing validation with authorisation**: a perfectly valid UUID of someone else's invoice is still forbidden.

## Interview follow-ups
**Q: Why are parameterised queries stronger than escaping?** A: Escaping tries to make data safe inside a code string and depends on charset/context correctness. Parameterisation sends structure and values separately; the database never parses the value as SQL, so there is nothing to escape incorrectly.

**Q: How do you stop SSRF when users legitimately supply arbitrary URLs?** A: Constrain the fetcher, not just the URL: scheme allowlist, DNS resolution with private-range rejection, IP pinning against rebinding, per-redirect revalidation, timeouts/size caps, and an egress segment with no internal routes or credentials.

**Q: What is second-order injection?** A: Input is stored safely (parameterised) but later retrieved and concatenated into a query, shell command, or page without encoding. The fix is to apply sink-appropriate defences at every use, not only at entry.

**Q: Where does validation belong in a microservices system?** A: At every trust boundary — gateway for coarse shape/size, each service for its own domain rules — because internal callers can be compromised or buggy. Shared schema definitions (e.g. protobuf/JSON Schema) keep rules consistent.

**Q: A WAF is in place. Are you done?** A: No. A WAF pattern-matches known attacks and is bypassable; it buys detection and virtual patching time. The primary controls remain parameterisation, encoding, allowlists, and network segmentation.

## Deep dive — derivations, edge cases and decision rules

**Mechanism analysis: why allowlists shrink attack space multiplicatively.** Model an input field as accepting a language $L$ of strings. A denylist tries to enumerate the complement — dangerous strings — which is effectively unbounded because encodings multiply representations: a payload of $k$ special characters, each expressible in $e$ encodings (raw, URL, double-URL, Unicode, hex), has up to $e^k$ surface forms, so a filter matching literal forms must cover an exponential family. An allowlist instead defines $L$ directly, e.g. a UUID is exactly 36 characters from a 16-symbol alphabet in fixed positions, so acceptance is a membership test with no enumeration of attacks. The same counting explains SSRF range checks: IPv4 private/reserved space is a small set of prefixes, but textual forms of one address (dotted, decimal integer, hex, octal, IPv6-mapped) are many, hence validating the parsed, resolved address rather than the string. Formally, for a fetcher the safety predicate must hold at connect time:

$$\text{safe} \iff \forall a \in \text{resolve}(host)_{t_{\text{connect}}}:\ a \notin \mathcal{P}$$

where $\mathcal{P}$ is the union of private, loopback, link-local and reserved prefixes, and the universal quantifier matters: if DNS returns one public and one private record, clients may choose either, so any private record must reject the whole resolution. Pinning the validated address closes the gap between $t_{\text{check}}$ and $t_{\text{connect}}$ that rebinding exploits.

**Second hypothetical example.** Hypothetical: a webhook-delivery service lets customers register callback URLs, sending 800,000 deliveries/day with a 5 s timeout. Suppose 0.1% of registered URLs are malicious probes — 800/day aimed at metadata or internal admin ports. With resolve-check-pin plus redirect revalidation, all are refused before connecting, at a cost of one extra DNS lookup per delivery (cacheable for 30 s, so roughly 27,000 lookups/day per popular host set). Sensitivity: if delivery volume doubles to 1.6 million/day, lookup and connection costs double linearly but probe success stays zero, because the predicate is per-connection, not rate-based. If timeout halves to 2.5 s, slow legitimate receivers start failing — say p99 receiver latency is 3 s, so failures jump from under 1% to several percent — while security is unchanged. If redirect limit rises from 3 to 10, attacker hops get more chances to find a checker bug, so each hop must re-run the full predicate; cost grows only for redirecting endpoints.

**Edge cases beyond the basics.** (1) *Parser differentials:* your validator and the HTTP library disagree on URLs with backslashes, tabs, or `@` userinfo, so the checked host is not the connected host; use one parser end to end. (2) *0.0.0.0 and IPv6 zone IDs* reach local services on some stacks despite not looking like loopback. (3) *Redirect to a different scheme* (https to http, or to gopher/file in exotic clients) downgrades protections. (4) *Second-order SSRF:* a stored URL fetched later by a batch job running with broader network access than the request path that validated it. (5) *Injection into logs and terminals:* unescaped input forging log lines or ANSI escapes attacking operators. (6) *Mass assignment:* binding a whole JSON body to an ORM object lets callers set `is_admin` fields that passed syntactic validation. (7) *GraphQL/NoSQL operator injection:* JSON values like `{"$ne": null}` where a string was expected, defeated by strict type checks, not string escaping.

**Decision rules.** If destinations are known in advance, then use a host allowlist, because it removes the entire resolved-address problem rather than filtering it. If users supply arbitrary URLs, then resolve-check-pin with per-redirect revalidation in an egress-only segment, because string checks cannot survive rebinding. If a value reaches SQL, shell, LDAP, or HTML, then use that sink's parameterisation/encoding, because generic sanitising cannot match every context. If input shape is fixed (IDs, enums, dates), then parse into a typed value and reject on failure, because a parsed UUID cannot contain a payload. If a parser is complex (XML, YAML, archives), then disable external entities/custom tags and cap expansion, because parser features are code execution by another name. If validation fails, then return a generic error and log details server-side, because verbose errors are reconnaissance.

### Sources
- [OWASP SSRF Prevention Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html)
- [OWASP SQL Injection Prevention Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/SQL_Injection_Prevention_Cheat_Sheet.html)

## Cheat sheet
- Data stays data: parameterised queries, exec arg arrays, context-aware output encoding, data-only deserialisation.
- Allowlist > denylist; validate type/length/range/enum server-side; reject, don't repair.
- SSRF: https only, resolve-then-check IP ranges, pin IP (anti-rebinding), revalidate redirects, egress-only segment, IMDSv2.
- Block 169.254.169.254, 127/8, 10/8, 172.16/12, 192.168/16, ::1, fc00::/7 at connect time.
- Caps everywhere: body size, JSON depth, decompression ratio, regex complexity, fetch timeout/bytes.
