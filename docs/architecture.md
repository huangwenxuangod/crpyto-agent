# Architecture

```text
Bitget public spot + perpetual APIs
                 |
                 v
          Market normalizer
                 |
                 v
       Dynamic Pool Agent
                 |
                 v
         Four Risk Gates
                 |
                 v
   DynamicCarryController
                 |
                 v
 PairedCarryExecutor state machine
                 |
                 v
      JSONL decisions + orders
```

The controller and executor boundary mirrors Hummingbot V2. The current paper
adapter is deterministic; a future adapter can use the official Hummingbot
Bitget spot and perpetual connectors without changing Agent or risk logic.

The GetAgent package under `playbooks/` is deliberately isolated. GetAgent
sandbox code may import `getagent.*`, NautilusTrader and approved scientific
packages, but it must not import direct exchange clients. This boundary prevents
the local integration code from leaking into an invalid Playbook upload.
