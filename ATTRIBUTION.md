# Attribution and provenance

Orca Micro is maintained by Jason Brashear / Web Dev Today at
https://github.com/webdevtodayjason/orca-micro.

## FreeMicro is the foundation

This repository derives from Eli Benveniste's MIT-licensed
[FreeMicro](https://github.com/eliBenven/freemicro), starting at commit
[`64258eb6cc3312a43f9f9f86d87e55e0b609ccc5`](https://github.com/eliBenven/freemicro/commit/64258eb6cc3312a43f9f9f86d87e55e0b609ccc5)
(FreeMicro 0.5.0, July 27, 2026).

Original Git history and the original copyright notice are retained. Most
implementation, tests, hardware protocol documentation, and inherited guides
are FreeMicro work. In particular, we did not independently invent its IOKit
transport, report framing, LED protocol, state engine, or stable slot resolver.

This derivative adds Orca CLI state discovery and terminal focus, device-layer
gating, a Work Louder Input profile, integration tests, and project-specific
documentation. It retains the `freemicro` Python package/CLI name for compatibility.

## Other projects and vendors

- [Orca](https://github.com/stablyai/orca), by Stably and its contributors,
  provides the workspace, agent-state, and terminal APIs used by the adapter.
- [Work Louder](https://worklouder.cc/) makes the hardware, firmware, and Input.
  The profile schema was checked against a user export and the installed Input
  application for interoperability. Vendor application code and firmware are
  not included in this contribution.
- [OpenAI's Work Louder collaboration](https://openai.com/supply/co-lab/work-louder/)
  created the Codex Micro product experience.

Brand names identify compatible products; they do not imply endorsement.
See [LICENSE](LICENSE) for the MIT license. New Orca-specific contributions
are also provided under MIT.
