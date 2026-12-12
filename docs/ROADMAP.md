# Roadmap (mapped to a 6-month, 3-tranche Open Humans Project Grant)

**Tranche 1 – foundation (this repo, v0.1 done):** parsers, confidence-tagged fields, daily/weekly engine, privacy allow-list, N-of-1 module, CLI, CI.
Done: parser run on one real Android Timeline export (stays and path points handled; timezone auto-detected). Still to do: iOS exports and a multi-week real trace; register the project in Open Humans (Direct Sharing); test `openhumans.upload` live.

**Tranche 2 – deployed on Open Humans:** browser-based local runner (WebAssembly or JS port) so members need no install; coarse open PM2.5 and apparent-temperature grids with documented licences; one joined analysis against a health stream already on Open Humans; user guide.

**Tranche 3 – maintained for 6 months:** bug response, second exposure (e.g. smoke or pollen), community donation flow for coordinate-free series, write-up and evaluation against ground-truth stations.

**Validation to run before any public claim:** compare computed exposure with a reference where truth is known (e.g. a personal sensor), and report error by confidence tier.
