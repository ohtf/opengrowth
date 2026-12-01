# Changelog

All notable changes to opengrowth are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versioning follows [SemVer](https://semver.org/spec/v2.0.0.html) and [spec/versioning.md](spec/versioning.md).

## [0.1.0] - 2026-12-01

### Added

- **server**: A health check in keys and values, naming the API reference ([db18a8d](https://github.com/ohtf/opengrowth/commit/db18a8d177e419acf25ab0c9055946886eb558b1))
- **deploy**: APISIX between Caddy and opengrowth, with a rate limit (R58) ([3f534aa](https://github.com/ohtf/opengrowth/commit/3f534aae0d100e2b444f71867cd006e5b0c5f76e))
- **deploy**: Prepare any Ubuntu server for the demo, not only a new one (R58) ([529892c](https://github.com/ohtf/opengrowth/commit/529892c93283935e7479e149c0ee5873a9825d35))
- **deploy**: A demo server on Hetzner, deployed when we choose (R58) ([940afaa](https://github.com/ohtf/opengrowth/commit/940afaadee2b875244c42116382715f47d6afa68))
- A container image for opengrowth serve, checked in CI (R58) ([cb10478](https://github.com/ohtf/opengrowth/commit/cb104789ab59ea6eeb0bbf4aff715f60e8eac91b))
- **cli**: Command-line reference pages generated from the help (R56) ([5e28876](https://github.com/ohtf/opengrowth/commit/5e28876c7e6e1726e0afe3c89acd15f160737466))
- **bench**: Publish the benchmarks on the site, measured more fairly (R54) ([0600163](https://github.com/ohtf/opengrowth/commit/0600163998202a9d04f2e6894685ffb4605c1740))
- **server**: Generate the OpenAPI document and publish it in Swagger UI (R49, R15) ([2bdc298](https://github.com/ohtf/opengrowth/commit/2bdc298f347dd6ca651132fffaf064250026e38c))
- **qms**: Check the documentation's wording against the intended purpose (R55) ([01f12ef](https://github.com/ohtf/opengrowth/commit/01f12ef458ad6eeb07d4c4068e287afeddc0347c))
- **docs**: Documentation site foundations, branded as OHTF (R48) ([26e8e60](https://github.com/ohtf/opengrowth/commit/26e8e60093914a0e5410fa635a7ba9ced3d13d9c))
- **server**: CORS for browser clients, resolving Q8 (R15) ([c41b024](https://github.com/ohtf/opengrowth/commit/c41b0242a2d5aff323fa40efbf1e7415fabb882b))
- The Turner and Trisomy 21 references; every upstream operation implemented (R9, R15, R20) ([6bb413b](https://github.com/ohtf/opengrowth/commit/6bb413bd003f4589fe6cf54aee80f670dbb2ac29))
- The CDC reference, all four operations, byte-identical to FastAPI (R9, R10, R13, R16) ([08d9961](https://github.com/ohtf/opengrowth/commit/08d99613496136f4789254a486b909f0bf32dc93))
- The WHO reference, all four operations, byte-identical to FastAPI (R9, R10, R13) ([3aef422](https://github.com/ohtf/opengrowth/commit/3aef422e5f2e4628e22833e668622171305a7614))
- **server**: POST /utilities/mid-parental-height for UK-WHO, byte-identical (R15) ([ec6b087](https://github.com/ohtf/opengrowth/commit/ec6b08753625a7787a63c926bdaa22562acc91a2))
- **server**: POST /uk-who/fictional-child-data, byte-identical to FastAPI (R15) ([e0caf0f](https://github.com/ohtf/opengrowth/commit/e0caf0fc6cdf8d7e4569f265228fc65f2b262673))
- **server**: POST /uk-who/chart-coordinates, byte-identical to FastAPI (R13, R15) ([2b49eeb](https://github.com/ohtf/opengrowth/commit/2b49eebf0a474328aa0d16dd30d57826d80c09f6))
- **normal**: SciPy's own ndtr and ndtri, translated, for bit-exact centiles (R32) ([2e35065](https://github.com/ohtf/opengrowth/commit/2e35065d71c2bff68401bd5217f02a96ee68f0dd))
- **qms**: Quality management system for opengrowth as a Class I device ([99d7ba3](https://github.com/ohtf/opengrowth/commit/99d7ba322afc8406a61c8cca35e0bc1e812d25f2))
- **cli**: `completions install`, matching clincalc ([b99bd00](https://github.com/ohtf/opengrowth/commit/b99bd00609c21c289dacfd3141fadaf2767b68ac))
- **cli**: Install a short `og` alias alongside `opengrowth` ([496840b](https://github.com/ohtf/opengrowth/commit/496840bf519f806118922323689e9634a723c687))
- **server**: `opengrowth serve`, byte-identical UK-WHO API outside provenance ([b05f5ee](https://github.com/ohtf/opengrowth/commit/b05f5eebf3f738f9a24919a2d2a0f4ab6154edfd))
- **core**: Full UK-WHO Measurement result, calendar ages, bands, and Python float text ([ca631f6](https://github.com/ohtf/opengrowth/commit/ca631f600117b9814ced835fdf9703dc526d8b87))
- UK-WHO SDS engine, verified runtime reference data, and CLI ([c0aeea2](https://github.com/ohtf/opengrowth/commit/c0aeea2378f5c4a05e01c8632c8eb06f62eebdd7))

### Changed

- **data**: Declare each table once (R46) ([e7e8512](https://github.com/ohtf/opengrowth/commit/e7e85121bf27df1ce470d5d80a6d5cac24af284b))
- **references**: One self-contained definition per growth reference (R46) ([c604841](https://github.com/ohtf/opengrowth/commit/c604841748221b95db0f51134399eb5f169470c9))
- One opengrowth crate with features, and embed the reference tables **[breaking]** ([fe24a57](https://github.com/ohtf/opengrowth/commit/fe24a57616e17c75aa8df0fef1d0e933ec3797dd))

### Documentation

- Release binaries embed the UK90 tables, with UKRI's terms (Q1) ([4b5d720](https://github.com/ohtf/opengrowth/commit/4b5d720b8d32a9cdc309c3798645e64dd68f37bd))
- Self-host the Atkinson Hyperlegible fonts ([e50e32a](https://github.com/ohtf/opengrowth/commit/e50e32ace9b570c2aa75577883ad8de411a5e209))
- Use Atkinson Hyperlegible Next and Mono, the OHTF typefaces ([0f215fd](https://github.com/ohtf/opengrowth/commit/0f215fd05af53555665185661e52019765cbd67d))
- The public demo server, in the docs and the OpenAPI document (R58) ([728da59](https://github.com/ohtf/opengrowth/commit/728da59d5d70a650123829ff8770ed754ec18f13))
- Point everything at the site, and check its links (R57, R30) ([5712f5f](https://github.com/ohtf/opengrowth/commit/5712f5fb6f39bcef9371c9c0945e3be5cc49de4f))
- Reference tables page, with the UK90 import route now tested (R30) ([5cabcd0](https://github.com/ohtf/opengrowth/commit/5cabcd089ae52747159e271cb1705b2ae558f1e2))
- Port the integration pages from the dGC documentation (R52, R36) ([f06a421](https://github.com/ohtf/opengrowth/commit/f06a42178d24b69f5dab49eaeca683fa9bfe3697))
- **standard**: Centile bands differ from the client specification (Category 2) ([48d8901](https://github.com/ohtf/opengrowth/commit/48d89012f6723273bb56e831e158058fc1fdabe2))
- Port the clinical and methods pages from the dGC documentation (R51) ([710d34e](https://github.com/ohtf/opengrowth/commit/710d34e4672346afce8c75225bf4304f9533d638))
- The differences from the RCPCH server, checked against the tests (R53) ([62c5f71](https://github.com/ohtf/opengrowth/commit/62c5f71e975ebf27131ac35c0c875b655c110bb8))
- Inventory and attribution for porting the dGC documentation (R50) ([dc044ee](https://github.com/ohtf/opengrowth/commit/dc044eeb253ac461328db9e83308d6522f5753a5))
- **roadmap**: Split the documentation site into R48 to R57 ([b9bcbb3](https://github.com/ohtf/opengrowth/commit/b9bcbb38ac6992409022f5900804283735784f7c))
- **spec**: Q16, whether to refuse a body not labelled as JSON ([aa14f07](https://github.com/ohtf/opengrowth/commit/aa14f07a66168af6f91fb63a1fb4ccf2e634e481))
- **spec**: Publish the OpenAPI document on the docs site, not at / (R15, R30) ([f4509ea](https://github.com/ohtf/opengrowth/commit/f4509ea32fe8b325b4974af385bc075b24db0ec8))
- **spec**: Q15, the open questions on CLARITY's tables, and the R47 decisions ([6c190bc](https://github.com/ohtf/opengrowth/commit/6c190bcb9f982020ceea8451c085e79343ad76d0))
- Bring the status lines up to date ([a23b0da](https://github.com/ohtf/opengrowth/commit/a23b0dae530cc91e3937b7c971284cd233d6adc2))
- **spec**: Adding published growth references; achondroplasia (R46, R47) ([47f7294](https://github.com/ohtf/opengrowth/commit/47f729426b378c27113ea19b4463ebc98869e412))
- **spec**: Restore three Category 3 entries an earlier edit deleted ([0855469](https://github.com/ohtf/opengrowth/commit/0855469a3b3681972f045c34a9cd409b72faed2c))
- **roadmap**: R15 now lists only CORS and the OpenAPI document at / ([82f7199](https://github.com/ohtf/opengrowth/commit/82f71992e48826e478f29d6acc1319e0f0809494))
- **roadmap**: R40 labels created; branch protection deferred during rapid iteration ([4aa33e3](https://github.com/ohtf/opengrowth/commit/4aa33e3983899a73f651396e6ab3fd4bd1ff8fff))
- Write the name as lowercase opengrowth throughout ([4bbe945](https://github.com/ohtf/opengrowth/commit/4bbe945c83a387b6cd1593047a725c9e27ec30c0))
- **roadmap**: Plan to bring the dGC documentation into this repo (R36) ([102fe28](https://github.com/ohtf/opengrowth/commit/102fe2803f298df7e5616ce97acba26447d9424f))
- HTTP conformance results, benchmark harness and first smoke run ([6cadcf5](https://github.com/ohtf/opengrowth/commit/6cadcf5cbb23b446c601b0f5bdd1c2e51142927b))
- **readme**: Add playtesting instructions ([c9ccee8](https://github.com/ohtf/opengrowth/commit/c9ccee85527b6f1e50a91a032e1ee682f2065bd9))
- Record slice results, byte-identical goal, and benchmark plan ([01a6900](https://github.com/ohtf/opengrowth/commit/01a69001a2114e48babf5a990224282a10fc3c0f))
- **spec**: Establish OpenGrowth as an OHTF reimplementation of rcpchgrowth ([1bc68fd](https://github.com/ohtf/opengrowth/commit/1bc68fdaa64042c61ed674a856c170d5a2a8fb65))

### Fixed

- **deploy**: Leave no log line for a request the rate limit refuses (R58) ([b0aae3b](https://github.com/ohtf/opengrowth/commit/b0aae3b06032cf2310ef8ebc207c2ae90c8b37b7))
- **deploy**: Retry the public check while Caddy gets its certificate ([edd8acc](https://github.com/ohtf/opengrowth/commit/edd8acc5f4b8b3c842e62880ab55f7814c89700e))
- **server**: Stop cleanly on SIGTERM, not only on Ctrl-C ([61a88be](https://github.com/ohtf/opengrowth/commit/61a88be6eec40574d05e633d921b7f7904b901ca))
- **server**: Compare the bearer token in constant time ([9959e49](https://github.com/ohtf/opengrowth/commit/9959e496fd5a74b10579fcd570abaeaa3b62290a))
- **server**: Make the 2 MiB request body limit explicit and list it ([22801cc](https://github.com/ohtf/opengrowth/commit/22801cc9ad9191b9444d88c7cbe88f5637daf5a8))
- **server**: The OpenAPI document declares everything the server sends (R49) ([c3cd1ad](https://github.com/ohtf/opengrowth/commit/c3cd1ad3e60802bf9302ab122675d7304a8984e4))
- **server**: Read request bodies as FastAPI does (Q16) ([5a4f257](https://github.com/ohtf/opengrowth/commit/5a4f2574903a0ec018ff65e840707071a1e28740))
- **provenance**: Take provenance from the engine, never the request (R22) ([55c6612](https://github.com/ohtf/opengrowth/commit/55c66123d9488acf43c4fd8a1b3ad975f8f4ab25))
- **qms**: Show cargo's error when the SOUP generator fails ([1b8ad5d](https://github.com/ohtf/opengrowth/commit/1b8ad5d118316548d096c95735994d3e8fdf945e))
- **server**: / no longer promises the OpenAPI document (R15) ([99c8606](https://github.com/ohtf/opengrowth/commit/99c86064b771c314c2bb9c9371617681f6ce0ba5))
- **normal**: Allow rather than expect manual_range_contains in ndtri ([a4b6b12](https://github.com/ohtf/opengrowth/commit/a4b6b12be54b9406fbf76ff425dcd9a9ae6e9a09))

### Reference tables

- Add CLARITY's achondroplasia tables as sources, not yet a reference (R47) ([fc24dee](https://github.com/ohtf/opengrowth/commit/fc24deea4389efb605e3385b83075e7ae4699a5b))
- Embed the Turner and Trisomy 21 tables ([fb94d5c](https://github.com/ohtf/opengrowth/commit/fb94d5cb85d78141261c05e1786e41cb4df016bb))
- Add the CDC 2000 tables and the earlier WHO infant table CDC uses ([1a8190a](https://github.com/ohtf/opengrowth/commit/1a8190a3e4d0d3ff5c3714fe139c14220dbb7649))
- Add the WHO 2007 growth reference, 5 to 19 years ([2c727e3](https://github.com/ohtf/opengrowth/commit/2c727e3c943db3bcb48bc556c49662242c1f74b3))

### Licence for the UK90 tables

The UK90 tables in this release belong to UK Research and Innovation (UKRI), not to opengrowth, which holds no licence for them and can grant none. UK-WHO depends on them: to use it, you need a licence from UKRI. See [NOTICE.md](https://github.com/ohtf/opengrowth/blob/v0.1.0/NOTICE.md).


