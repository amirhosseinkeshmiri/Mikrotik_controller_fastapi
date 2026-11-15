# MikroTik Network Monitoring — Project Architecture & Audit Document

**Document status:** Proposed architecture; discovery and approval required  
**Prepared:** 2026-10-05  
**Scope:** User authentication, active-session visibility, bandwidth accounting, flow telemetry, infrastructure monitoring, logging, security, and production rollout  
**Primary platform:** MikroTik RouterOS v7 (exact version and hardware are not yet verified)

> This is an architecture and execution handoff, not a copy-and-paste RouterOS configuration. Every placeholder and assumption must be verified against the real router. Back up the router, retain a trusted wired or out-of-band session, and use Safe Mode before changing it.

## Executive Summary

The current repository is a FastAPI/SQLite and Next.js HotSpot manager. Physical topology, router model, RouterOS version, WAN/LAN interfaces, current HotSpot state, and router reachability remain **unverified**. No claim in this document should be read as evidence that a feature is already configured.

The recommended target uses four distinct telemetry planes because no single protocol provides precise identity, usage, health, sessions, and security events:

| Plane | Source of truth | Purpose |
| --- | --- | --- |
| Identity and sessions | RADIUS authentication/accounting backed by PostgreSQL | Who logged in, when, from which device/address, and session totals |
| Traffic detail | RouterOS Traffic Flow using IPFIX to a flow collector | Conversations, protocols, destinations, ports, and byte/packet volumes |
| Device health and capacity | SNMPv3 polled by Prometheus `snmp_exporter` | Interface counters, CPU, memory, temperature, uptime, errors, discards |
| Events and audit | Remote syslog through Vector/rsyslog into Loki | Login/logout, firewall, interface, system, configuration, and warning events |

Grafana is the common visualization and alerting layer. PostgreSQL stores durable subscriber/session records; a flow-optimized store such as ClickHouse stores IPFIX records; Prometheus stores time-series metrics; Loki stores indexed log metadata and compressed logs. This separation prevents flow data from overwhelming the operational database.

“Precise” means counters can be reconciled and their limitations documented. It does **not** mean payload inspection, impossible attribution behind unknown NAT, or recording traffic that bypasses the router CPU. RouterOS Traffic Flow observes CPU-processed traffic; hardware-offloaded bridged traffic may not appear. Encrypted application traffic generally reveals endpoints and transport metadata, not URLs or content.

## 1. Current/Target Network Topology

### 1.1 Current-state audit

The only defensible current-state statement is:

- The application is designed around MikroTik HotSpot users.
- Authentication currently appears intended to use local `/ip hotspot user` entries; RADIUS has not been established.
- The expected management address `192.168.88.1:443` was previously unreachable from the development host.
- Router and client behavior have not been tested, and the discovery record at `docs/router/discovery.md` remains pending.

Before choosing a target access method, collect and sanitize the output described in `docs/mikrotik-hotspot-setup.md` and `scripts/router/read-only-discovery.rsc`. Record at minimum:

| Audit item | Required evidence | Status |
| --- | --- | --- |
| Hardware and software | Model, architecture, RouterOS version/packages, CPU/RAM/storage | Pending |
| Layer 2 | Bridges, bridge ports, VLAN filtering, hardware-offload flags, Wi-Fi membership | Pending |
| Layer 3 | Addresses, routes, VRFs, IPv6, WAN path, NAT | Pending |
| Access services | DHCP, HotSpot, PPP/PPPoE, RADIUS, active leases/sessions | Pending |
| Policy | Filter/raw/NAT/mangle rules, address lists, FastTrack, queues | Pending |
| Management | Services, listening addresses, users/groups, certificates, NTP, DNS | Pending |
| Telemetry | SNMP, Traffic Flow, logging actions, scripts/scheduler, existing collectors | Pending |
| Recovery | Export, encrypted backup, restore path, second management session | Pending |

### 1.2 Target logical topology

```text
                            Internet / ISP
                                  |
                          [WAN / upstream CPE]
                                  |
                     +------------+------------+
                     | MikroTik edge/gateway   |
                     | routing, NAT, firewall  |
                     | HotSpot/PPPoE, queues   |
                     +------+-----------+------+
                            |           |
                   trunk to managed   management VLAN
                       switch/APs       (administrators only)
                            |
              +-------------+-------------+
              |             |             |
        VLAN 10 Users  VLAN 20 Staff  VLAN 30 Guest/IoT
        HotSpot/PPPoE   802.1X/DHCP    HotSpot/DHCP

Telemetry VLAN (no user access)
  - FreeRADIUS + PostgreSQL: authentication, authorization, accounting
  - Flow collector + ClickHouse: IPFIX ingestion and traffic analysis
  - Prometheus + snmp_exporter: device and interface metrics
  - Vector/rsyslog + Loki: remote logs
  - Grafana: dashboards and alerts
  - Existing FastAPI service: controlled administration/reporting API
```

### 1.3 Authentication and connection model

Choose access control per network segment; do not stack HotSpot and PPPoE on the same client segment unless there is a tested, documented reason.

| Segment/use case | Recommended mechanism | Addressing | Identity quality | Notes |
| --- | --- | --- | --- | --- |
| Public/guest Wi-Fi | HotSpot + RADIUS | DHCP | Strong after portal login | Best fit for captive portal, vouchers, expiry, quotas, and session controls |
| Fixed subscribers/ISP-style service | PPPoE + RADIUS | Per-session pool/static assignment | Strong | Clear start/stop/interim accounting and per-user profiles; adds client configuration and MTU overhead |
| Trusted employee devices | WPA2/3-Enterprise or wired 802.1X + RADIUS | DHCP | Strong device/user identity | Preferred over a captive portal for managed devices; depends on AP/switch support |
| Simple LAN/IoT | DHCP reservations + VLAN/NAC policy | DHCP | Moderate/weak | MAC/IP is not a person and MAC randomization/spoofing must be expected |
| Network administration | Dedicated management VLAN + named admin AAA | Static/DHCP reservation | Strong | Never expose management services on user VLANs or the public Internet |

**Recommended initial decision:** retain HotSpot for the existing client network during migration, centralize it on RADIUS, and introduce VLAN separation. Adopt PPPoE only if the service model requires subscriber-grade sessions or the existing access network already uses it. Do not migrate authentication methods merely for monitoring; RADIUS accounting supports both.

### 1.4 VLAN and routing standard

Use one documented purpose per VLAN and one authoritative gateway. A starting plan, to be replaced with non-conflicting verified ranges, is:

| VLAN | Purpose | Client-to-router access | Inter-VLAN policy |
| --- | --- | --- | --- |
| 10 | Authenticated users | DHCP/DNS, HotSpot or PPPoE, Internet | Deny by default |
| 20 | Trusted staff | DHCP/DNS, approved internal services, Internet | Explicit allow list |
| 30 | Guest/IoT | DHCP/DNS, HotSpot if needed, Internet | Isolate clients; deny private/internal ranges |
| 90 | Network management | Router/switch/AP administration | Admin jump host only |
| 99 | Telemetry/services | RADIUS, SNMP poller, syslog, flow collector | Only required source/destination/ports |

VLAN IDs and subnets are examples, not implementation values. Confirm switch/AP VLAN capability, native VLAN behavior, bridge VLAN filtering, and an emergency untagged management path before enabling filtering.

### 1.5 Identity-to-traffic correlation

The authoritative correlation chain is:

```text
RADIUS user/account -> Acct-Session-Id -> assigned IP + MAC/NAS/port
       -> session start/interim/stop timestamps -> IPFIX source/destination tuple
       -> NAT translation context where required
```

Requirements for reliable attribution:

1. All infrastructure uses synchronized NTP and records UTC internally; dashboards may render Asia/Tehran.
2. RADIUS interim updates are enabled at a justified interval, initially 5 minutes.
3. Session records preserve username, NAS identifier/IP, service type, framed IP, calling-station ID/MAC, session ID, start/update/stop time, termination cause, and 64-bit input/output octets.
4. Address leases must not be reassigned in a way that makes overlapping time windows ambiguous.
5. Carrier-grade or shared NAT requires translation logging or correlation before NAT; public-IP flow alone cannot identify an internal user.
6. IPv6 identity and accounting must be designed explicitly; disabling IPv6 monitoring while clients have IPv6 creates a blind spot.
7. RouterOS, RADIUS, collector, and dashboard counter directions must be documented. “Input” from the NAS perspective may be “upload” from the user perspective.

## 2. Monitoring Tech Stack

### 2.1 Recommended production stack

| Function | Preferred component | Collection path | Rationale |
| --- | --- | --- | --- |
| AAA and session accounting | FreeRADIUS 3.x + PostgreSQL | RouterOS RADIUS requests and accounting | Durable identity/session source; supports HotSpot, PPP, and administrative AAA with separate policies |
| Flow collection | IPFIX collector such as `pmacct`/`nfacctd`, written to ClickHouse | RouterOS `/ip traffic-flow` over restricted telemetry network | High-volume conversation records and efficient aggregation |
| Metrics | Prometheus + `snmp_exporter` | SNMPv3 polling | Mature time-series model and Grafana integration; read-only polling |
| Logs | Vector or rsyslog receiver + Grafana Loki | RouterOS remote syslog, preferably over a protected network/tunnel | Central search and retention without using router storage as the archive |
| Visualization and alerting | Grafana + Alertmanager-compatible routing | Queries Prometheus, PostgreSQL, ClickHouse, Loki | One operational view across all telemetry planes |
| Administration API | Existing FastAPI application | RADIUS/operational database and restricted RouterOS API | Preserve business workflows; never make SQLite the authoritative high-volume telemetry store |
| Configuration backup | Encrypted off-router backups plus sanitized versioned exports | Scheduled and change-triggered procedure | Recovery and change audit |

### 2.2 Why not deploy every monitoring suite

- **Prometheus + Grafana** is the recommended metrics/dashboard baseline for this project.
- **Zabbix** is a valid alternative if the operations team wants integrated discovery, templates, triggers, inventory, and ticket-oriented monitoring. Zabbix provides an official MikroTik SNMP template. Choose Zabbix *instead of* Prometheus for the primary polling/alert engine, not as a duplicate poller without a business need.
- **ELK/OpenSearch** is justified when full-text log analytics, compliance search, or existing organizational expertise outweighs its operational cost. Loki is the leaner default for RouterOS operational logs.
- **The Dude** can assist small MikroTik-centric environments but should not be the authoritative identity, accounting, or long-term audit platform.
- **Torch, Packet Sniffer, and packet captures** are short-duration diagnostic tools. They are not continuous accounting systems and may collect sensitive payloads.

### 2.3 Collection matrix and intervals

| Data | Mechanism | Initial interval/behavior | Key outputs |
| --- | --- | --- | --- |
| Interface counters | SNMPv3 | 30 seconds; 64-bit counters | Throughput, utilization, errors, discards |
| Device health | SNMPv3 | 60 seconds | CPU, memory, storage, voltage/temperature where exposed, uptime |
| Availability | ICMP and SNMP | 15–30 seconds with multi-sample alerting | Loss, latency, scrape failure |
| User sessions | RADIUS accounting | Start/stop + 5-minute interim updates | Active sessions, duration, byte totals, termination cause |
| Traffic conversations | IPFIX | Unsampled initially; tune after capacity test | 5-tuple, interfaces, bytes, packets, timestamps |
| Security/system events | Remote syslog | Event-driven | AAA failures, firewall actions, service/config/system changes |
| Configuration state | Sanitized export/diff | Before/after every approved change; scheduled daily | Drift, audit, rollback reference |
| Application health | Prometheus/OpenMetrics endpoint | 15–30 seconds | API latency/errors, DB pool, router integration status |

Do not poll expensive or unstable OIDs aggressively. Benchmark CPU, flow rate, packet loss, collector lag, and database growth before tightening intervals.

### 2.4 Minimum dashboards

1. **Network overview:** router availability, WAN status, CPU/RAM/storage/temperature, traffic by interface, packet loss, error/discard rate.
2. **Subscriber overview:** authenticated/active/failed sessions, concurrent users, session duration, usage by user/profile/VLAN, abnormal disconnects.
3. **Capacity:** 95th-percentile WAN traffic, queue drops, congestion periods, top internal consumers, growth trend.
4. **Flow analysis:** top talkers, protocols, destination AS/country only if a lawful enrichment source is approved, east-west traffic, scans, unusual ports.
5. **Security/audit:** administrator logins, failed management access, firewall deny trends, configuration changes, NTP/log/collector failures.
6. **Telemetry health:** scrape age, IPFIX packet/drop rate, syslog lag, RADIUS accounting delay, database size, backup age.

Avoid high-cardinality Prometheus labels such as username, client IP, MAC, session ID, or destination IP. Keep per-user/session data in PostgreSQL/ClickHouse and expose only bounded aggregates as metrics.

### 2.5 Initial alerts and service objectives

| Condition | Initial trigger | Severity |
| --- | --- | --- |
| Router unavailable | 3 consecutive failures or 90 seconds | Critical |
| WAN down | Link/routing failure for 60 seconds | Critical |
| CPU saturation | >85% for 10 minutes; >95% for 3 minutes | Warning/Critical |
| Memory/storage pressure | >85% sustained / insufficient backup space | Warning |
| Interface errors/discards | Rate above tested baseline and nonzero sustained trend | Warning |
| Bandwidth saturation | >90% of usable link for 10 minutes plus queue drops | Warning |
| RADIUS unavailable | Two nodes failed or auth/accounting error rate exceeds threshold | Critical |
| Accounting silence | Active sessions exist but no interim updates for >2 intervals | Critical |
| Flow export gap | No flows during known traffic for 2–5 minutes | Warning |
| Log pipeline gap | No heartbeat/event ingestion beyond expected window | Warning |
| Time drift | >2 seconds between infrastructure nodes | Critical for attribution |
| Backup stale | No verified backup within 24 hours or before a change | Critical/change blocker |

Thresholds must be baselined and tuned. Alert on symptoms requiring action, not every transient event.

## 3. Core MikroTik Requirements

### 3.1 Platform prerequisites

- Use a supported stable RouterOS v7 release approved for the actual hardware; document upgrade and rollback compatibility.
- Set a unique identity, correct timezone display, NTP client, DNS behavior, and explicit management addresses.
- Create a management VLAN/VRF where feasible. Permit WinBox/SSH/HTTPS/API/SNMP only from named administration or telemetry hosts.
- Disable unused services and insecure management protocols. Use certificates and a dedicated least-privilege API account for the FastAPI backend.
- Maintain interface lists such as `WAN`, `LAN`, `MGMT`, and `TELEMETRY`; policy should refer to lists and documented address lists rather than fragile physical names.
- Preserve a tested emergency recovery path before changing bridge/VLAN/firewall rules.

### 3.2 RADIUS, HotSpot, PPP, DHCP, and sessions

- Configure redundant RADIUS endpoints if availability requires it; use unique shared secrets, restricted source/destination addresses, and RadSec/IPsec/WireGuard where exposure warrants transport protection.
- Keep HotSpot, PPP, and router-administration RADIUS policies separated by service type and authorization rules.
- Enable accounting start, stop, and interim updates. Define simultaneous-session behavior and a stale-session cleanup policy.
- Treat RADIUS `reply` attributes as policy: rate limits, address pools, session timeout, idle timeout, VLAN/profile, and quota decisions must be reviewed and tested.
- For DHCP-only networks, export lease events to remote logs and maintain reservation/IPAM data, but do not equate a DHCP hostname or MAC address with a verified person.
- Query `/ip hotspot active`, `/ppp active`, and DHCP leases for near-real-time operational status; use RADIUS accounting as the durable historical record.

### 3.3 Firewall and mangle rules

Use the minimum rules necessary for classification and policy:

- **Input chain:** default deny after established/related and explicitly approved ICMP/management/telemetry. Drop invalid traffic. Never permit management broadly from user or WAN networks.
- **Forward chain:** default deny between security zones, allow established/related, drop invalid, permit documented user-to-Internet flows, block unsolicited WAN ingress, and isolate guest/IoT clients.
- **Raw table:** use only for validated early-drop cases; raw rules can bypass connection tracking assumptions.
- **Mangle:** mark connections first, then packets/routing where required. Use deterministic names and comments. Do not use mangle merely to count traffic that SNMP, accounting, queues, or IPFIX already measure.
- **FastTrack:** audit before enabling. FastTrack can bypass queues, IPsec, connection tracking paths, and accounting behavior relevant to the design. Exclude traffic that requires queueing, marking, or complete observation, or disable FastTrack until validation proves it safe.
- **Logging:** never log every packet in a high-volume rule. Apply rate limits, log only actionable transitions/denies, and use distinct prefixes that the log pipeline can parse.

Maintain a rule register for every project rule: immutable ID, chain, match, action, owner, justification, change ticket, created date, expiration/review date, counter expectation, and rollback instruction.

### 3.4 Queue Trees and Simple Queues

Choose one primary bandwidth-control model per traffic class:

- **Simple Queues:** suitable for a small number of users or dynamically generated per-subscriber limits. Easy to understand, but a large ordered list can become expensive and hard to audit.
- **Queue Trees:** preferred for hierarchical aggregate shaping by WAN, service class, VLAN, or customer group. They require correct packet/connection marks and a carefully selected parent.
- **PCQ:** appropriate for fair sharing among many clients, provided classifier direction and address family are correct.

Standards:

1. Shape to the verified usable bottleneck, normally slightly below the carrier rate when the MikroTik must control the queue.
2. Define upload/download direction from the client perspective in names and dashboards.
3. Avoid overlapping Simple Queues and Queue Trees unless precedence and packet path are fully tested.
4. Record `max-limit`, guaranteed rate/`limit-at`, burst policy, priority, queue type, parent, and business owner.
5. Monitor queue rate, queued bytes/packets, drops, and latency under load.
6. Validate with controlled bidirectional tests and real clients; a speed test alone is not an acceptance test.

### 3.5 Traffic Flow/IPFIX

- Prefer IPFIX (or NetFlow v9 if collector compatibility requires it) and export only to the dedicated collector address over the telemetry network.
- Begin without packet sampling for the pilot. Introduce a documented sampling ratio only if router or collector capacity requires it, and ensure dashboards scale sampled counts correctly.
- Select interfaces deliberately. “All” can create duplication or collect unnecessary management/internal flows.
- Keep active/inactive timeouts aligned with the collector and reporting use case; smaller values improve timeliness but increase flow volume.
- Verify collector templates, clock alignment, interface indexes, IPv4/IPv6 fields, flow direction, NAT visibility, and packet loss.
- Account for the RouterOS limitation that Traffic Flow sees CPU-processed traffic, not all hardware-offloaded bridged traffic. Route monitored user VLANs through the observation point or add switch telemetry where Layer-2 visibility is required.

### 3.6 SNMP

- Use SNMPv3 authentication and privacy where supported and interoperable; do not enable write access.
- Restrict requests at both the SNMP community/user configuration and firewall to the poller source IP.
- Store secrets in a secret manager or protected service configuration, never in Git or dashboard exports.
- Poll 64-bit interface counters and detect counter resets after reboot or interface recreation.
- Track interface identity by stable name/comment plus index reconciliation; interface indexes can change.
- Monitor poll duration/timeouts because expensive SNMP queries can themselves become an operational problem.

### 3.7 Logging

Create specific remote actions and topic selectors for:

- `critical`, `error`, and `warning`;
- `system`, `account`, and authentication/AAA-related events;
- `hotspot`, `ppp`/`pppoe`, `radius`, `dhcp`, and relevant wireless topics;
- selected `firewall` rules with explicit prefixes;
- interface/link and routing changes;
- script failures and backup/telemetry health.

Keep the router’s in-memory log for immediate troubleshooting, but treat the remote system as the audit archive. Test message parsing, timestamps, hostname/router identity, loss behavior, and disk-full handling. Do not enable verbose/debug topics indefinitely in production.

### 3.8 Scripting and scheduler

RouterOS scripts should be small, deterministic, idempotent where possible, and never the primary accounting database. Approved uses include:

- telemetry heartbeat and health checks;
- configuration backup orchestration to a protected destination;
- safe notification of WAN transition or certificate expiry;
- reconciliation/export of bounded operational state when no native collector exists.

Every script must have an owner, version, least-privilege policy, timeout/error path, log prefix, test evidence, rollback method, and secret-handling review. Avoid fetching unsigned remote code, embedding credentials, making uncontrolled loops, or automatically changing firewall/routing based on a single failed probe.

### 3.9 Configuration templates, not executable instructions

The execution assistant may use the following as a checklist of RouterOS areas after discovery, not as literal commands:

```routeros
/system/resource/print
/system/package/print
/interface/bridge/print detail
/interface/bridge/vlan/print detail
/interface/bridge/port/print detail
/ip/firewall/{raw,filter,nat,mangle}/print detail stats
/ip/hotspot/print detail
/ppp/active/print detail
/radius/print detail
/radius/incoming/print
/ip/traffic-flow/print
/ip/traffic-flow/target/print detail
/snmp/print
/system/logging/print detail
/system/logging/action/print detail
/queue/simple/print detail stats
/queue/tree/print detail stats
/system/script/print detail
/system/scheduler/print detail
```

Sanitize secrets and personally identifying/network-sensitive fields before saving output in this repository.

## 4. System Rules & Security Policies

### 4.1 Foundational rules

1. **Default deny:** network access, management access, database access, and dashboard access are denied unless explicitly allowed.
2. **Named accountability:** no shared administrator accounts. Human, service, emergency, and RADIUS client identities are separate.
3. **Least privilege:** monitoring is read-only; configuration automation has only the permissions required for an approved workflow.
4. **Change control:** discovery, backup, peer review, maintenance window, Safe Mode, validation, and rollback are mandatory for network changes.
5. **Data minimization:** collect metadata needed for security, capacity, support, and agreed accounting; do not collect content by default.
6. **Source-of-truth discipline:** RADIUS/PostgreSQL owns session history, IPFIX/ClickHouse owns flows, Prometheus owns metrics, Loki owns logs, and the configuration system owns intended state.
7. **Time integrity:** all nodes use redundant trusted NTP sources and UTC storage.
8. **No silent gaps:** collectors, data age, dropped records, clock drift, backups, and storage capacity are monitored like production services.

### 4.2 Access-control matrix

| Role | Router | Grafana | RADIUS/PostgreSQL | Flow/log data | Configuration changes |
| --- | --- | --- | --- | --- | --- |
| Network administrator | Named MFA/jump-host access; full only as required | Admin | Limited operational access | Search as required | Approved and audited |
| NOC operator | Read-only/troubleshooting commands | Editor/alert manager | Session lookup | Bounded search | No direct changes |
| Support | No router shell by default | Viewer | User/session lookup with masking | No raw flow access by default | None |
| Security auditor | Read-only exported evidence | Viewer/audit | Read-only audit views | Read-only, case-scoped | None |
| Service accounts | Source-IP restricted, scoped policy | API only if required | Per-service DB role | Write-only ingestion or read-only query | No interactive login |

Use MFA at the identity provider/jump host/VPN and Grafana. RouterOS local break-glass credentials must be unique, sealed, monitored, and tested on a defined schedule.

### 4.3 Privacy and acceptable monitoring

- Publish an authorized monitoring purpose, scope, and user notice appropriate to the organization and jurisdiction before collection begins.
- Treat usernames, MAC addresses, IP assignments, destinations, timestamps, and session records as personal or sensitive data.
- Do not store payloads, DNS query content, full URLs, or packet captures continuously without separate legal approval and a documented incident purpose.
- Apply role-based masking/pseudonymization in routine dashboards. Raw per-user and destination detail should require a support/security purpose.
- Record who queried sensitive data, what scope they accessed, and when.
- Establish processes for legal hold, access/correction/deletion requests where applicable, incident disclosure, and securely deleting expired data.
- Obtain local legal/privacy review; this document is a technical policy proposal, not legal advice.

### 4.4 Retention and storage policy

Approve retention based on legal and business requirements. A privacy-conscious starting point is:

| Dataset | Hot retention | Aggregate/archive | Rationale |
| --- | --- | --- | --- |
| Raw IPFIX flows | 30 days | Daily per-user/VLAN/protocol aggregates for 12 months | Short forensic window; longer capacity/accounting trends without full destination detail |
| RADIUS session/accounting | 12 months | Up to 24 months only if billing/regulation requires | User support, disputes, and usage reporting |
| Infrastructure metrics | 90 days at full resolution | 13 months downsampled | Capacity and seasonal comparison |
| Operational syslog | 90 days | 12 months for security/admin audit events | Troubleshooting plus audit evidence |
| Administrative/configuration audit | 12 months minimum | Per policy/legal requirement | Accountability and incident reconstruction |
| Packet captures | Case-specific, normally 24–72 hours | None unless evidence hold approved | High sensitivity and storage cost |
| Backups | Daily 30 days; monthly 12 months | Per recovery policy | Recoverability, not surveillance |

Automate expiry at the storage layer, verify deletions, encrypt disks and backups, and monitor forecasted capacity. A retention change requires the data owner and security/privacy approval.

### 4.5 Secrets, encryption, and platform hardening

- Store RADIUS shared secrets, SNMPv3 credentials, database passwords, API tokens, private keys, and backup passwords outside Git in a secrets manager or root-owned protected files.
- Encrypt administrative and database traffic in transit; put UDP-only telemetry on a dedicated trusted network or protected tunnel.
- Encrypt storage and backups at rest. Keep at least one offline/immutable recovery copy where risk warrants it.
- Patch RouterOS and monitoring services on a risk-based schedule; test firmware and database migrations in staging.
- Restrict egress from telemetry servers, disable unused packages/services, and use host firewalls.
- Back up Grafana provisioning, dashboards, alert rules, collector configs, database schemas, and RouterOS exports—not only data.

### 4.6 Audit evidence and operational records

For each production change retain:

- request/owner/approver and maintenance window;
- sanitized pre-change discovery and counters;
- text export and encrypted backup identifiers plus verified storage location;
- exact commands or automation revision;
- before/after configuration diff with secret fields removed;
- functional, security, performance, telemetry, and rollback test results;
- unexpected effects and final disposition.

Success is not merely “the dashboard has data.” Accounting must reconcile, telemetry loss must be detectable, access must be restricted, and recovery must be demonstrated.

## 5. Implementation Phase Roadmap

### Phase 0 — Governance and requirements

**Actions**

1. Name the service owner, network owner, data owner, security reviewer, and on-call team.
2. Define user populations, concurrent sessions, peak throughput, sites/routers, IPv6 requirement, billing/reporting needs, and availability objectives.
3. Approve privacy notice, lawful purpose, retention, privileged access, and incident procedures.
4. Decide HotSpot versus PPPoE/802.1X/DHCP per segment and Prometheus versus Zabbix as the primary monitoring engine.
5. Define measurable acceptance criteria and an explicit non-goal list.

**Exit gate:** signed architecture decisions, data policy, capacity inputs, and accountable owners.

### Phase 1 — Discovery, baseline, and recovery

**Actions**

1. Establish trusted local/out-of-band access and a second management session.
2. Complete `docs/router/discovery.md`; diagram physical and logical paths.
3. Export configuration, create an encrypted binary backup, download both off-router, and test the recovery procedure on compatible spare/lab equipment where possible.
4. Capture 7–14 days of baseline interface/CPU/memory/session/latency data without changing forwarding policy.
5. Audit FastTrack, hardware offload, NAT, IPv6, queueing, existing RADIUS, and current logging because they change observability.
6. Estimate events/second, flows/second, active series, log volume, and database growth with at least 30% headroom.

**Exit gate:** verified current-state diagram, restorable backup, baseline report, capacity estimate, and no unresolved WAN/LAN identity ambiguity.

### Phase 2 — Build the management and telemetry foundation

**Actions**

1. Create isolated management and telemetry networks with firewall allow lists.
2. Deploy redundant NTP, internal DNS as required, TLS certificates, secret management, and administrator identity/MFA path.
3. Deploy PostgreSQL/FreeRADIUS, Prometheus/snmp_exporter, Grafana, Loki/log receiver, and the IPFIX collector/ClickHouse in staging.
4. Configure backups, restore tests, storage alerts, service supervision, and collector self-monitoring before ingesting production data.
5. Define configuration-as-code/provisioning for dashboards, alert rules, collector parsers, database migrations, and service configs.

**Exit gate:** hardened staging stack survives restart, backup/restore is demonstrated, and telemetry-pipeline health is visible.

### Phase 3 — Read-only router telemetry pilot

**Actions**

1. Enable source-restricted read-only SNMPv3 and validate every required OID/counter.
2. Enable selected remote logging topics and verify timestamps, identity, parsing, rate, and loss behavior.
3. Enable IPFIX for one controlled interface/VLAN without sampling; validate templates, direction, duplication, NAT fields, IPv6, hardware-offload blind spots, and router CPU.
4. Build minimum dashboards and alerts, then induce safe test failures such as stopping a collector or disconnecting a lab interface.
5. Compare interface SNMP octets, queue counters, IPFIX totals, and a controlled transfer over identical time windows; document expected differences.

**Exit gate:** no material forwarding impact, known counter variance, tested gap alerts, and capacity within limits.

### Phase 4 — Central authentication and accounting

**Actions**

1. Model users, groups/profiles, quotas, rate limits, expiration, simultaneous sessions, and termination behavior in staging.
2. Integrate one test HotSpot/PPPoE service with RADIUS while retaining a local break-glass path.
3. Validate accept/reject, timeout, interim updates, disconnect, NAS restart, RADIUS outage/failover, stale sessions, byte rollover, and timezone behavior.
4. Correlate a controlled user transfer across RADIUS totals, RouterOS session counters, queue counters, and IPFIX.
5. Migrate a small pilot group, monitor for at least one representative usage cycle, then expand in batches with rollback at each batch.

**Exit gate:** user/session attribution meets the defined tolerance, failure modes are safe, and support can diagnose a session without router-admin access.

### Phase 5 — Segmentation, firewall, and bandwidth policy

**Actions**

1. Implement VLANs and inter-zone firewall policy in a lab or maintenance window, preserving emergency management.
2. Add only required mangle marks and confirm packet/connection counters.
3. Implement Simple Queues or Queue Trees according to the approved model; explicitly handle/exclude FastTrack.
4. Test client isolation, DHCP/DNS, authentication, IPv4/IPv6, roaming/reconnect, management denial, throughput, latency under load, queue fairness, and failover.
5. Review rule registers and remove temporary test allowances.

**Exit gate:** segmentation and bandwidth acceptance tests pass, no bypass path exists, and rollback has been rehearsed.

### Phase 6 — Production rollout

**Actions**

1. Freeze unrelated changes and publish the maintenance/support plan.
2. Take new backups and capture pre-change state.
3. Roll out by site/VLAN/user cohort with explicit go/no-go checkpoints.
4. Watch router resources, authentication latency/failure, active sessions, collector loss, database lag, queue drops, DNS/DHCP, WAN performance, and support volume.
5. Roll back the affected cohort when a stop condition is reached; do not improvise broad firewall changes under pressure.
6. Produce a post-change report and sanitize/store evidence.

**Exit gate:** agreed soak period completes, all critical alerts are clear, monitoring gaps are resolved, and owners sign operational acceptance.

### Phase 7 — Operations and continuous audit

**Actions**

- Daily: review critical alerts, ingestion gaps, failed backups, RADIUS failures, storage forecast, and time drift.
- Weekly: review capacity, top anomalies, stale accounts/sessions, interface errors, and unresolved support patterns.
- Monthly: patch review, privileged-access review, rule/exception expiry, restore sample, retention/deletion verification, and dashboard usefulness review.
- Quarterly: disaster-recovery exercise, firewall/AAA/access recertification, flow/accounting reconciliation sample, capacity forecast, and incident tabletop.
- Annually: architecture, privacy impact, retention basis, vendor lifecycle, and hardware capacity review.

**Exit gate:** continuous; findings create owned, dated remediation items.

## Acceptance Tests and Audit Checklist

### Functional

- [ ] Valid users connect through the intended method; invalid/disabled/expired users cannot.
- [ ] Active session shows user, assigned address, MAC/calling station, start time, NAS, and service type.
- [ ] Disconnect/logout produces an accounting stop with a valid termination cause.
- [ ] DHCP, DNS, NAT, IPv4, and IPv6 work only as designed per VLAN.
- [ ] User-to-user and inter-VLAN isolation match policy.

### Accounting and observability

- [ ] Controlled transfers reconcile across endpoint measurement, RADIUS, interface/queue counters, and IPFIX within an approved tolerance and time window.
- [ ] Upload/download direction is consistent in every report.
- [ ] Long sessions survive interim updates, counter growth, reconnects, and NAS/collector restart.
- [ ] Flow visibility limitations from hardware offload/FastTrack/NAT are tested and documented.
- [ ] Collector loss, accounting silence, scrape failure, log gaps, clock drift, and stale backups alert successfully.

### Security and privacy

- [ ] WAN/user networks cannot reach management, SNMP, RADIUS, databases, collectors, or Grafana.
- [ ] Named roles and service accounts have only approved permissions; shared/default accounts are removed or disabled.
- [ ] Secrets are absent from Git, logs, exports, dashboards, and tickets.
- [ ] Sensitive queries and administrator changes are audited.
- [ ] Retention expiry and secure deletion are automated and verified.

### Resilience and rollback

- [ ] Loss of one collector does not interrupt forwarding/authentication beyond the approved design.
- [ ] RADIUS failover and the chosen fail-open/fail-closed behavior are tested and documented.
- [ ] Disk full, database unavailable, NTP failure, and monitoring-stack restart are tested in staging.
- [ ] Router backup restore and targeted rollback are rehearsed from a trusted management path.
- [ ] Dashboards and alerts recover without silent historical corruption after component restart.

## Decisions the Execution Assistant Must Resolve Before Configuration

1. Exact router model, RouterOS version, forwarding capacity, and free resources.
2. Verified WAN, client, trunk, management, and telemetry interfaces/VLANs.
3. Current bridge hardware offload and FastTrack behavior.
4. Authentication choice per segment and whether RADIUS must be highly available.
5. IPv6 scope and attribution design.
6. Expected concurrent users, flows/second, peak throughput, and storage budget.
7. Approved retention and privacy jurisdiction/notice.
8. Prometheus stack or Zabbix as the primary health-monitoring platform.
9. Flow collector implementation and whether NAT translation visibility is sufficient.
10. Queue policy, rate plans, fairness model, and business owner.
11. Recovery method and tested out-of-band access.

No production mutation should begin while any item that affects packet path, management reachability, attribution, privacy, or recovery remains unresolved.

## References

- [MikroTik RouterOS Traffic Flow](https://help.mikrotik.com/docs/spaces/ROS/pages/21102653/Traffic%2BFlow) — supported formats, sampling, fields, and CPU/hardware-offload visibility limitation.
- [MikroTik RouterOS Packet Flow](https://help.mikrotik.com/docs/spaces/ROS/pages/328227/Packet%2BFlow%2Bin%2BRouterOS) — rule-chain and forwarding-path behavior.
- [MikroTik RouterOS SNMP](https://help.mikrotik.com/docs/spaces/ROS/pages/8978519/SNMP) — agent configuration and operational behavior.
- [MikroTik RouterOS Logging](https://help.mikrotik.com/docs/spaces/ROS/pages/328094/Log) — logging topics, actions, formats, and remote logging.
- [MikroTik RouterOS HotSpot](https://help.mikrotik.com/docs/spaces/ROS/pages/56459266/HotSpot+-+Captive+portal) — captive portal and authentication behavior.
- [Zabbix standardized network-device templates](https://www.zabbix.com/documentation/current/en/manual/config/templates_out_of_the_box/network_devices) — official MikroTik SNMP template availability.
- [Prometheus SNMP exporter](https://github.com/prometheus/snmp_exporter) — SNMP-to-Prometheus collection architecture.

