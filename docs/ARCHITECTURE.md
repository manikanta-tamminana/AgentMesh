# Architecture

AgentMesh is a modular monolith with a browser dashboard, one API process, autonomous local agent policies, and persistent SQLite state. It does not require an LLM service, API key or paid account. Unlike an open multi-tenant network, this is a controlled synthetic demo with a trusted enrollment authority.

```mermaid
flowchart LR
    H[Human oversight] --> API[FastAPI]
    D[Dashboard] <--> API
    API --> R[Agent registry and permissions]
    API --> O[Task orchestrator]
    O --> C[Coordinator policy]
    C --> S[Capability-based discovery]
    S --> R
    C --> A[Analyst policy]
    A --> V[Independent verifier]
    V --> T[Trust and reputation]
    T --> P[Proof of collaboration]
    R --> DB[(SQLite)]
    O --> DB
    T --> DB
    P --> DB
    API --> X[Synthetic attack lab]
    X --> R
    X --> V
```

```mermaid
sequenceDiagram
    participant H as Human
    participant C as Coordinator
    participant R as Registry
    participant A as Analyst
    participant V as Verifier
    participant T as Trust engine
    H->>C: Reconcile synthetic invoices
    C->>R: Discover authorized partners
    R-->>C: Ranked candidates and reasons
    C->>A: Assign task
    A-->>C: Signed computed result
    C->>V: Request independent verification
    V-->>T: Verification outcome and evidence
    T-->>H: Settlement and receipt
```

## Trust boundary

All enrolled identities and records are synthetic. Public-key signatures authenticate messages, not the real-world identity or honesty of the owner. The demo operator and host process are trusted; local control endpoints are intentionally not an Internet-facing authentication layer. An attacker with the host, database, or an agent's private key may exceed the demo threat model. Never expose the demo to an untrusted network without adding operator authentication, hardening, quotas, secure key management, and audited enrollment.

Design goals: evidence-backed collaboration, reproducibility, local human control and explicit limitations rather than claims of Byzantine-proof consensus or absolute Sybil resistance.
