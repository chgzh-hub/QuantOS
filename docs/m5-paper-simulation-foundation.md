# M5 Deterministic Paper Simulation Foundation

`DeterministicPaperFillModelV1` is an engineering model, not a market-microstructure model. It consumes only an explicit immutable `PaperMarketContext`; it performs no Provider call, cache lookup, research-data lookup, or Strategy-state price lookup. OPEN contexts can produce deterministic full, none, partial, or ordered multi-partial fill fixtures. CLOSED, HALTED, missing-price, mismatched-policy, and mismatched-authority cases fail safe.

Broker order identity is derived from client order identity, venue authority, and scenario identity. Fill identity binds request, venue order, market context, scenario, model, and deterministic sequence before entering the M4 strong BrokerFillEvent identity. Explicit fixture timestamps replace wall-clock time. Replaying identical inputs returns identical submission, fill, provenance, and audit facts.

M5-01 validates architecture, determinism, reproducibility, and integration only. It does not validate realistic slippage, liquidity, latency, commission, queue position, fill probability, market impact, or strategy performance. Research datasets and 2027 remain untouched.
