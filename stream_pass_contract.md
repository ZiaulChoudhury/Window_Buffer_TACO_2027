# Agent brief: hybrid window-buffer stream legalization pass

You are an **independent agent**. Your job is the **feed schedule**: a **parameterized host function** (C/C++) that walks a tensor in hybrid strip order and talks to the window buffer **only through compiler intrinsics**. Optional: a small codegen wrapper (`legalize.py`) that emits a call to that function.

You do **not** add RISC-V encodings, Piccolo decode, MMIO, or LLVM ISel. Another team lowers `__win_*` to **new RISC-V instructions** that target the window FU ([`part2_design.md`](part2_design.md) Stage 0). You implement **x86 mocks** of the same intrinsic names so you can test now.

---

## 0. Mission

**Rewrite how a stencil/conv *input tensor* is accessed** so the sequence of loads is a legal feed for a hybrid column–row window buffer, issued through **`__win_*` intrinsics** (mocked here; RISC-V insns later).

The buffer does not accept row-major sliding `K×K` neighborhoods. It accepts **vertical strips** (fixed column, consecutive rows), first a **FILL** phase then **STEADY** phases, sweeping columns left to right.

You **do not** implement convolution, MAC, or hardware. You **do** change access order and grouping.

---

## 1. Scope (v0 you must ship)

| In | Out |
|----|-----|
| Dense **row-major** tensors `[H,W]` or `[D,H,W]`, 8-bit elements | NCHW/NHWC, padding, non-unit stride |
| `K`, `P`, stride **= 1** | `P < K` (hardware has extra fill; do not invent it) |
| Require `(H - (K-1)) % P == 0` and `P >= K` (reject otherwise) | Remainder padding / next-slice fill (v1) |
| Parameterized `stream_feed(T,H,W,K,P)` using `__win_*` | MLIR dialect, LLVM ISel, Piccolo decode |
| YAML optional → schedule JSON + generated call | Piccolo MMIO, custom insn encodings |
| Host **mock** of `__win_*` + tests on x86 | Bluespec, Verilator, `paper_code` RTL edits |
| `D=1` fully tested; `D>1` as repeated 2D slices, no pack-ring required | Transpose–pack host buffer (optional v1, same strip order) |

**Do not modify:** `Piccolo/`, `Window_Buffer_TACO_2027/*.tex`, `part2_design.md`, `LineBuffer/paper_code/` RTL (you may **read** `host.cpp` / `testLine.bsv` for golden semantics).

**Put new code in:** `processor/LineBuffer/stream_pass/` (create this tree).

---

## 2. Workspace and references (read-only)

| Path | Why |
|------|-----|
| This file | **Normative.** If RTL comments disagree with §4 for v0, **this file wins** for v0. |
| `LineBuffer/paper_code/testLine.bsv` rule `cpuLoad` | 2D visit order: `lateral_load(r_c+i, c_c)`, then `c_c++`, wrap `c_c==IMG-1` then `r_c += RX` (`RX` is `P`) |
| `LineBuffer/paper_code/host.cpp` | Image `image[i][j] = (i+1)*(j+1)%100`; window-sum goldens `generate_windows1/2` (different `REPL1`/`REPL2` — see §7) |
| `Window_Buffer_TACO_2027/architecture.tex` subsection Host Interface | Multi-slice transpose–pack (v1 only) |

You do not need a running Bluesim for v0.

---

## 3. Input to the pass

A **tensor descriptor** plus **window attributes**. v0 format is YAML (fields below are required).

### 3.1 Tensor (IFMAP / activation)

| Field | Required | Meaning |
|-------|----------|---------|
| `name` | yes | identifier |
| `shape` | yes | `[H, W]` or `[D, H, W]`. Rows `H`, columns `W` (`I_c = W`), depth `D` (default 1) |
| `layout` | yes | must be `row_major`. Element `(d,y,x)` at index `((d*H+y)*W + x)` |
| `elem_bits` | yes | v0: `8` |

No base pointer required in YAML (generated C uses a `uint8_t *` / `uint8_t img[H][W]` argument).

**Weights are not an input to the rewrite.** Do not stream them.

### 3.2 Window

| Field | Required | Meaning |
|-------|----------|---------|
| `K` | yes | `K×K` window, unit stride |
| `P` | yes | STEADY strip height = windows issued per STEADY column-step |
| `stride` | yes | v0: `1` only |

### 3.3 Example

```yaml
tensor:
  name: ifmap
  shape: [32, 32]       # H, W
  layout: row_major
  elem_bits: 8
window:
  K: 3
  P: 8
  stride: 1
```

**Reject** (non-zero exit, error on stderr) if: `layout != row_major`, `stride != 1`, `elem_bits != 8`, `P < K`, `(H - (K-1)) % P != 0`, `H < K`, `W < K`.

---

## 4. Access-pattern rewrite (normative)

### 4.1 Illegal source pattern (what you replace)

Driving loops over window origin `(y, x)`:

```
for y = 0 .. H-K
  for x = 0 .. W-K
    load tensor[y : y+K, x : x+K]
```

### 4.2 Legal target pattern (what you must emit)

A **strip** is a column segment of height `h`:

```
strip(d, c, r0, h)[i] = tensor[d, r0+i, c]    for i = 0 .. h-1
```

`c ∈ [0, W)`. `d ∈ [0, D)`.

**Emit order for each depth slice `d` (v0):**

```
FILL:
  for c = 0, 1, ..., W-1:
    emit strip(d, c, r0=0, h=K-1)

STEADY:
  for r0 = (K-1), (K-1)+P, (K-1)+2P, ...  while r0 + P <= H:
    for c = 0, 1, ..., W-1:
      emit strip(d, c, r0, h=P)
```

If `D > 1`, run the same two phases for `d = 0, 1, ..., D-1` in order (independent slices; no padding from the next slice in v0).

**Index meaning for the CPU:** every load for the buffer is `x = c` (fixed), `y ∈ [r0, r0+h)`. The CPU does **not** load a `K×K` tile for the buffer. Windows are obtained from `stream_get_windows` after STEADY puts (see §6).

### 4.3 Alignment with `testLine.bsv` (2D, `D=1`)

`cpuLoad` fills a vector of length `RX` (`P`) from `lateral_load(r_c+i, c_c)` and advances `c_c` then `r_c`. That is STEADY. FILL in the paper is the first `(K-1)` rows, one column at a time — emit it **before** the STEADY nest even if the Bluesim TB packs FILL differently. **Your golden for v0 is §4.2**, not a cycle-accurate RTL trace.

---

## 5. Outputs the agent must produce

Working directory: `LineBuffer/stream_pass/`.

### 5.1 Tool: `legalize.py`

```
python3 legalize.py <input.yaml> --out-dir <dir>
```

Writes:

1. **`schedule.json`** — ordered list of strips:

```json
[
  {"phase": "FILL", "d": 0, "c": 0, "r0": 0, "h": 2},
  ...
  {"phase": "STEADY", "d": 0, "c": 0, "r0": 2, "h": 8}
]
```

`h` must be `K-1` for FILL and `P` for STEADY.

2. **`feed.c` / `stream_feed.cpp`** — parameterized driver. This **is** the v0 product; YAML codegen is optional.

```c
void stream_feed(const uint8_t *tensor, int D, int H, int W, int K, int P);
```

`tensor` is row-major `[D][H][W]` (or `[H][W]` if D=1). The function must:

- `__win_cfg(K, P, W)`
- `__win_put(elems, h)` for every strip in §4.2 order
- after **each STEADY** put, `__win_get(dst, P)` (local buffer; MAC optional / out of scope)

Do **not** emit MMIO, Piccolo includes, or inline `.insn`. Only `__win_*`.

3. **`dump_schedule.txt`** (optional but useful) — one strip per line: `FILL d=0 c=3 r0=0 h=2`.

### 5.2 Intrinsics: `window_intrin.h` + `window_intrin_mock.c`

These names are the **compiler intrinsic surface**. On RISC-V they will lower to `win.cfg` / `win.put` / `win.get` (another team). On x86 they are a mock.

```c
#ifndef WINDOW_INTRIN_H
#define WINDOW_INTRIN_H

#include <stdint.h>

void __win_cfg(int k, int p, int width);
void __win_put(const void *strip, int h);
void __win_get(void *dst, int p);
unsigned __win_stat(void);

/* mock-only */
void __win_mock_bind(const uint8_t *tensor, int D, int H, int W);
void __win_mock_reset(void);

#endif
```

**`__win_put`:** `strip` is `h` bytes (v0 8-bit), `strip[i]` = row `r0+i` at the current column.

**`__win_get`:** write `P` windows of `K×K` 8-bit elements. Fix layout in a comment (`out[(p * K + ky) * K + kx]`) and stick to it. Mock may zero-fill if you only test strip order in v0.

**Mock must record** every `put` as `(h, bytes)` for tests.

---

## 6. Tests the agent must add and pass

Directory: `LineBuffer/stream_pass/tests/`.

Use image `T[y][x] = ((y+1)*(x+1)) % 100` (`D=1`).

### Test 1 — schedule shape

YAML: `H=W=32`, `K=3`, `P=8` (legal: `(32-2)%8==0`, `P>=K`).

- FILL count = `W` = 32, each `h=2`, `r0=0`, `c=0..31`
- STEADY bands: `r0` in `{2,10,18,26}` (four bands), each band `W` strips, `h=8`
- Total strips = `32 + 4*32 = 160`

### Test 2 — payload vs enumerator

Independent enumerator (you write it, same §4.2) builds expected bytes for each strip from `T`. Diff vs mock recorded puts. **Mismatch = fail.**

### Test 3 — reject

YAML with `P=2`, `K=5` must exit non-zero.

### Test 4 — `feed.c` compiles against mock

`gcc -std=c99 -I. feed.c window_intrin_mock.c test_driver.c` (driver fills `T` and calls `stream_feed`). Run; Test 2 still holds.

Add `tests/run.sh` that runs 1–4.

**v0 is done when `tests/run.sh` exits 0.**

---

## 7. Window golden (optional stretch, not blocking v0)

`host.cpp` `generate_windows1` uses height `REPL1 = P-K+1` then `generate_windows2` steps `REPL2=P`. That matches a **different** early-window RTL path (`P>=K`). Do **not** treat that as the FILL/STEADY strip enumerator. If you add a window-contents test, define origins from §4.2 STEADY: after strip `(c, r0, P)`, the **P** windows’ top-left rows are `r0-(K-1) .. r0-(K-1)+P-1` with top-left column `c` — **only if** FILL has already supplied rows `0..K-2`. Verify this geometry before asserting against `host.cpp`.

---

## 8. Suggested files

```
LineBuffer/stream_pass/
  README.md          # how to run legalize.py and tests/run.sh
  stream_feed.c          # parameterized driver (primary)
  window_intrin.h
  window_intrin_mock.c
  legalize.py            # optional YAML → schedule.json
  tests/run.sh
  tests/t32_k3_p8.yaml
  tests/t_reject_p_lt_k.yaml
  tests/test_driver.c
  tests/enumerator.py  # or inlined in run.sh
```

Generated `schedule.json` / `feed.c` may live under `tests/out/` (gitignored) or be regenerated every test run.

---

## 9. Non-goals (do not do these in this assignment)

- Piccolo decode, LLVM ISel, insn encodings, MMIO, CSRs, `0xC000_2000`
- Editing `mkLine` / `mkMerge` / `part2_design.md` / the TACO TeX
- MLIR, LLVM passes, FlowPix
- Transpose–pack ring, `H % P != 0`, `P < K` fill
- Claiming end-to-end SoC speedup

---

## 10. Handoff (when v0 passes)

In `LineBuffer/stream_pass/README.md` state:

- How to run `stream_feed` and tests
- Intrinsic API (`__win_cfg` / `__win_put` / `__win_get`)
- That RISC-V codegen must lower those names to **`win.*` instructions** targeting the window FU, without changing `stream_feed`

Do not invent encodings or MMIO.

---

## 11. Revision log

| Date | Change |
|------|--------|
| 2026-11-28 | Split from Part II hardware plan |
| 2026-11-28 | Rewritten as **standalone agent brief**: scope, YAML in, §4.2 order, artifacts, tests, do-not-touch |
