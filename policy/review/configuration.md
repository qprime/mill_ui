---
name: "MillUI"
language_version: 20
compiler: "gcc"
domain: "application"
exclude_topics: []
exclude_ids: []
replace_ids: []
---

# Project policy overlay

Use the neutral C++20 / GCC / application projection for Mill UI's native CAM extension. The compiler source is pinned to `50c974060401916ad8a3dacc658496fb2295f453`. The lock records the bundled corpus and projection format. Keep local rules under `context/` and follow the [maintenance workflow](https://github.com/qprime/mill_ui/blob/main/docs/cpp-build.md#c-policy) when regenerating or upgrading.
