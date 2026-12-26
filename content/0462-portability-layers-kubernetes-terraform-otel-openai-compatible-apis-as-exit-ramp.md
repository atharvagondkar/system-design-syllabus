---
title: Portability layers: Kubernetes, Terraform, OTel, OpenAI-compatible APIs as exit ramps
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 462
---

## Definition

A portability layer is an abstraction that reduces the cost of moving a workload between providers or back on premises. The main layers are Kubernetes for compute orchestration, Terraform or OpenTofu for infrastructure as code, OpenTelemetry for observability instrumentation, and OpenAI-compatible APIs for model access. None of them makes a workload provider-independent by itself; each converts a rewrite into a reconfiguration for the parts it covers, while identity, storage semantics, networking, and managed data services remain provider-specific. Portability is therefore a purchased option: you pay an ongoing abstraction tax to keep an exit credible.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |  Kubernetes, Terraform, OTel, OpenAI-  |
           |     compatible APIs as exit ramps      |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Think of portability layers as standard-gauge railway track. Trains still need compatible stations, signalling, and power, but the track gauge stops being the reason a route is impossible. Kubernetes standardises how containers are scheduled and exposed; it does not standardise the load balancer, storage class, or IAM binding underneath. The engineering judgement is deciding which layers are worth standardising for your actual exit risk, because every abstraction also blocks access to the provider features that would have made life easier.

## How it works / Formal theory

Price the option honestly. The exit cost without layers is a rewrite of deployment, instrumentation, and model integration plus data migration. With layers, it is re-pointing registries, re-creating provider-specific resources, and re-validating behaviour differences:

```text
exit_cost = data_migration + identity_rework + platform_rebuild + revalidation
portability_value = P(exit within horizon) x (exit_cost_without - exit_cost_with)
adopt layer if portability_value > abstraction_tax_per_year x horizon
```

Kubernetes portability requires discipline: avoid provider-specific annotations in core manifests or isolate them in overlays, use standard Ingress or Gateway API, and treat storage classes and CSI drivers as per-cloud configuration. Terraform portability is weaker than it looks: the language is portable, but resources are not; an `aws_instance` and a `google_compute_instance` share nothing but syntax, so portability comes from module interfaces you design, with per-cloud implementations behind them. OpenTelemetry is the cleanest win: instrument once with OTel APIs and export to any backend, keeping traces, metrics, and logs vendor-neutral. OpenAI-compatible APIs standardise chat-completion shapes, but tokenisation, tool-calling quirks, rate limits, and safety filters still differ per provider, so a gateway with per-provider adapters and eval suites per model is the real layer.

Data is the least portable layer: object storage APIs are close to S3-compatible in many places, but databases, queues, and vector stores carry semantics that export tools only partly capture. Exit ramps must be rehearsed: restore the export into the target and run the workload, or the option is theoretical.

## Worked example

Hypothetical: a platform team standardises on Kubernetes, Terraform modules with cloud-specific implementations, OpenTelemetry, and an internal model gateway speaking an OpenAI-compatible API. When a customer requires deployment in a second cloud, the stateless services move in two weeks: manifests need new storage classes and ingress annotations, Terraform modules get a second implementation, dashboards re-point to the same OTel pipeline. The hard parts are the managed Postgres failover semantics, the queue's ordering guarantees, and re-running model evals because the same-named model behaves differently behind the compatible API. Total effort is one quarter for a small team instead of a rewrite, which is the option paying out, but nobody sensible calls it lift-and-shift.

## Comparisons & trade-offs

| Layer | Standardises | Still provider-specific | Tax |
|---|---|---|---|
| Kubernetes | Scheduling, service discovery, rollout | LB, storage, IAM, node pools | Operating a platform; lowest-common-denominator features |
| Terraform/OpenTofu | Workflow, state, module interface | Every resource type | Module design and dual implementations |
| OpenTelemetry | Instrumentation and export format | Backend features, sampling economics | Minor; mostly discipline |
| OpenAI-compatible API | Request/response shape | Tokeniser, tools, limits, safety, quality | Gateway plus per-model evals |
| OCI containers | Image format and runtime | Orchestration around them | Small; near-universal |

OpenTelemetry and containers are cheap options with broad payoff. Kubernetes is a platform commitment. Terraform portability is an interface-design exercise, not a property of the tool.

## Failure modes & traps

- Portability theatre: Kubernetes everywhere, but every service calls provider SDKs directly for queues, secrets, and storage.
- Leaky annotations and storage classes copied between clusters, failing silently or provisioning the wrong performance tier.
- Terraform state and modules so provider-shaped that the second implementation is a rewrite wearing the same variable names.
- Assuming OpenAI-compatible means behaviour-identical; prompts, tool calls, and refusal behaviour need per-provider evals.
- Unrehearsed exit: exports exist but have never been restored, so recovery time is unknown.
- Paying the tax with no plausible exit: abstraction over a single-cloud product with no regulatory or customer driver.

## Interview follow-ups

**Q: Does Kubernetes make you cloud-portable?** A: It standardises orchestration, not load balancing, storage, IAM, or managed data services; it cuts exit cost for stateless tiers if provider specifics are isolated in overlays.

**Q: Where is Terraform portable and where not?** A: Language, workflow, and state are portable; resources are provider-specific, so portability comes from module interfaces with per-cloud implementations.

**Q: Cheapest high-value portability layer?** A: OpenTelemetry instrumentation and OCI images: small tax, and observability and packaging move anywhere.

**Q: What breaks behind an OpenAI-compatible API?** A: Tokenisation, tool-calling details, rate limits, safety behaviour, and model quality; keep per-provider adapters and eval suites.

**Q: How do you prove an exit ramp works?** A: Rehearse it: restore exports into the target cloud, run the workload, measure time and gaps, and repeat on a cadence.

## Cheat sheet

- Portability is an option: pay tax only if exit probability x saving justifies it.
- K8s standardises scheduling; LB/storage/IAM stay provider-specific.
- Terraform syntax travels, resources do not; design module interfaces.
- OTel + OCI containers: cheapest, broadest payoff.
- Data and identity are the least portable layers; rehearse restores.

## Primary sources


- AWS Documentation, Well-Architected Framework pillars (six pillars): https://docs.aws.amazon.com/wellarchitected/latest/framework/workloads.html
- AWS Documentation, What Is AWS Control Tower? (landing zone, controls, Account Factory): https://docs.aws.amazon.com/controltower/latest/userguide/what-is-control-tower.html
- Google Cloud Documentation, Landing zone design in Google Cloud: https://cloud.google.com/architecture/landing-zones
