---
title: RBAC vs ABAC and permission modelling
group: 11 · Security & privacy
order: 220
---
# RBAC vs ABAC and permission modelling

## Definition

Permission modelling defines how a system decides who may do what. RBAC (role-based access control) assigns permissions to roles and roles to users — admin, editor, viewer. ABAC (attribute-based) evaluates policies over attributes of user, resource, action, and context — department, ownership, time, device posture, data classification. Relationship-based models (ReBAC, as in Google Zanzibar) derive permission from graph relationships: owner of a document, member of a group that can edit a folder. Real systems layer them: roles for coarse capability, attributes and relationships for the fine grain where data actually lives.

## Intuition

Roles answer 'what kind of person is this?' while most real questions are 'what is this person's relationship to this specific thing, right now?' A manager may approve expenses, but not their own; a doctor may view records, but only their patients'. Pure RBAC forces those distinctions into ever more roles — the role-explosion smell — while pure ABAC can become an unreadable policy soup. Modelling well means matching the mechanism to the shape of each rule instead of forcing one mechanism everywhere.

## Diagram

```
RBAC: [User] -> [Roles] -> [Permissions] -> [Allow/deny]
ABAC: [Policy(user attrs, resource attrs, context)] -> [Allow/deny]
      deny by default; log every decision
```

## How it works / Formal theory

RBAC design: define permissions as verb-resource pairs (invoice:approve), bundle into roles aligned with job functions, support role hierarchy sparingly, and review assignments regularly. Its strengths are auditability — 'who can approve invoices?' is a role lookup — and administrative simplicity. It breaks when permission depends on the object: ownership, tenancy, sharing, and segregation-of-duties rules all strain role-only models.

ABAC policies evaluate attributes at decision time, enabling context rules: allow if user.department == resource.department and device is managed and data classification ≤ user clearance. Policy engines (OPA/Rego, Cedar) make policies testable code with decision logs. ReBAC stores relationship tuples (user, relation, object) and checks reachability — viewer via group membership via folder parent — scaling to billions of tuples in Zanzibar-style systems with consistency tokens for read-after-write permission checks.

```
RBAC: user → roles → permissions            (coarse, auditable)
ABAC: policy(user_attrs, resource_attrs, context) → allow/deny
ReBAC: check(user, viewer, doc) via relationship graph traversal
deny by default; explicit deny overrides; log every decision
```

Multi-tenancy adds a hard boundary: tenant isolation checks precede all finer logic, and cross-tenant access must be structurally impossible, not policy-dependent. Permission changes need propagation semantics — revoking access should take effect in seconds, with caches invalidated — and audit trails answering who granted what, when, and who exercised it.

## Worked example

Hypothetical: a finance platform starts with roles — clerk, manager, admin — then requirements arrive: managers approve only their team's invoices, never their own, above $10,000 needs a second approver, and auditors read everything but modify nothing. RBAC alone spawns roles per team per threshold. The layered model keeps roles for coarse capability (invoice:approve), ABAC attributes for team match, amount threshold, and segregation of duties, and relationship checks for invoice ownership. An access review can still answer 'who can approve?' from roles, while policy tests cover the contextual rules. Each mechanism carries the rules shaped like it.

Access reviews close the governance loop: managers periodically re-certify team members' roles, dormant permissions expire automatically, and break-glass elevation is just-in-time with approval and expiry rather than standing admin rights. Permission analytics — who actually exercised which permission recently — identifies over-provisioning that reviews miss, since unused access is pure risk. Modelling decisions should be revisited as the product grows: the role set that fit a startup becomes the audit finding of a regulated enterprise if nobody redesigns it deliberately.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| RBAC | Auditable, simple administration, matches org charts | Role explosion when permission depends on object/context |
| ABAC | Context-aware: ownership, department, device, classification | Policy complexity; harder to answer 'who can do X?' |
| ReBAC (Zanzibar-style) | Sharing/ownership graphs modelled naturally; scales hugely | Graph infrastructure; consistency semantics to design |
| Hard-coded checks in app code | Fast to start, no new components | Scattered, unauditable, inconsistent; gaps breed IDORs |

## Failure modes & traps

- Role explosion — hundreds of near-duplicate roles encoding team, region, and threshold combinations.
- Permissions checked in UI only, with APIs trusting any authenticated caller.
- Tenant boundary treated as just another policy rule instead of a structural isolation check first.
- Revocation cached for hours, so removed access keeps working long after offboarding.
- No decision logging, making access reviews and breach scoping impossible.
- Admin role granted broadly for convenience, collapsing least privilege into a single master key.

## Interview follow-ups

**Q1. RBAC or ABAC for a new system?** Start RBAC for coarse capability; add ABAC/ReBAC where rules depend on ownership, context, or sharing — most mature systems layer all three.

**Q2. What signals role explosion?** Roles multiplying by team/region/threshold permutations; those dimensions belong in attributes or relationships.

**Q3. How fast must revocation propagate?** Seconds for sensitive access; design cache invalidation and token lifetimes around that requirement.

**Q4. Why centralise policy?** Consistent enforcement, testable rules, decision logs, and one place to audit — scattered checks are where gaps hide.

## Deep dive — derivations, edge cases and decision rules

**Combinatorics of role explosion.** RBAC fails arithmetically before it fails conceptually. If permission depends on $d$ independent dimensions with $n_1, n_2, \ldots, n_d$ values — team, region, seniority, product line — encoding them as roles needs up to $\prod_i n_i$ roles, while encoding them as attributes needs $\sum_i n_i$ attribute values plus one policy. With 12 teams, 6 regions, and 4 seniority bands, roles multiply to 288 combinations; attributes sum to 22 values. The same arithmetic governs evaluation cost in relationship models: a check traversing group nesting of depth $h$ with branching factor $b$ touches up to $b^h$ tuples in the worst case, which is why Zanzibar-style systems cache, bound rewrite depth, and materialise large group memberships rather than traversing naively. Policy evaluation latency also belongs in the request budget: if authorisation adds $p$ milliseconds and a request fans out to $k$ checked objects (a list page of 50 documents), naive per-object checks cost $50p$ serially, so list endpoints need either batched checks or permission-filtered queries — and the filtering must happen before pagination, or page sizes and counts leak the existence of hidden items:

$$\text{roles}_{\text{encoded}} = \prod_{i=1}^{d} n_i \qquad \text{vs.} \qquad \text{attributes} = \sum_{i=1}^{d} n_i$$

Freshness has a similar budget: revocation lag equals cache TTL plus token lifetime plus replication delay, and that sum, not any single component, is the number to compare against the requirement.

**Second example (hypothetical).** A hypothetical university system has 60,000 students, 4,000 staff, 900 courses, and rules like "teaching assistants may grade only their section's submissions, never their own coursework, during the marking window." Pure RBAC would need a role per course-section per term: 900 courses averaging 3 sections gives 2,700 roles recreated each term, with assignment churn to match. The layered model keeps 6 coarse roles, attributes for section, term, and marking-window dates, and a relationship check for submission ownership. Sensitivity check: doubling sections per course to 6 doubles RBAC roles to 5,400 and doubles assignment operations, while the attribute model changes one attribute value per assistant. Halving the marking window, conversely, costs the attribute model a date change and costs RBAC a mass role revocation at a fixed hour. Dimensions that change frequently belong in attributes precisely because their churn multiplies under roles.

**Edge cases beyond the usual list.** Cyclic group membership (A in B, B in A) makes naive traversal loop; engines need visited-set or depth bounds. Stale attributes are quieter than stale roles: an HR feed that lags a department transfer keeps ABAC granting the old department's data. Segregation-of-duties violations can arise dynamically — a user who legitimately holds two roles must still not approve their own request — which no static role assignment can express. Break-glass elevation that never expires becomes standing admin. "Who can access X?" reverse queries are easy in RBAC, hard in ABAC, and need index support in ReBAC, so audit requirements should shape the model early. Orphaned tuples after object deletion can resurrect access if IDs are reused.

**Decision rules.** If a rule mentions a specific object, owner, or sharing relationship, then model it as ABAC or ReBAC, because roles cannot name objects. If auditors must enumerate who holds a capability, then keep a role layer, because reverse queries over policies are painful. If revocation must bite in seconds, then bound cache TTL plus token life to seconds and test the sum, because each layer individually "fast" can still compose slowly. If tenant isolation is required, then check tenant before any policy evaluation, because a policy bug must not become a cross-tenant breach.

### Sources
- [Zanzibar: Google's Consistent, Global Authorization System](https://research.google/pubs/zanzibar-googles-consistent-global-authorization-system/)
- [NIST Role Based Access Control project](https://csrc.nist.gov/projects/role-based-access-control)

## Cheat sheet

- RBAC: user→roles→permissions, coarse and auditable.
- ABAC: policy over user/resource/context attributes; ReBAC: relationship graph.
- Layer them; match mechanism to rule shape; deny by default.
- Tenant isolation is structural and checked first.
- Log decisions; revocation propagates in seconds; review access regularly.
