# Part II plan: window buffer as a RISC-V FU + host feed driver

**Status:** Plan, with rough sketches. Sketches show intent; they are not final code.

**Parent:** [`paper_design.md`](paper_design.md)  
**Window RTL:** `processor/LineBuffer/paper_code/` (`linebuffer.bsv`, `merger.bsv`; [`code_walk.md`](../LineBuffer/paper_code/code_walk.md))  
**CPU:** `processor/Piccolo/` + `processor/Piccolo/sdk/`  
**Feed-driver notes (optional detail):** [`stream_pass_contract.md`](stream_pass_contract.md) — treat as the **host `stream_feed` + `__win_*` mock** brief, **not** a compiler-pass product.  
**SoC plug-in POC:** [`../Piccolo/window_poc/README.md`](../Piccolo/window_poc/README.md) — MMIO `accel0` wrapping real **`mkLine`+`mkMerge`** (4×4 / K=3; P=4 and P=2); `__win_*` C demos check all four 3×3 windows (**PASS**).  
**Stage 1 Near_Mem POC:** Stage2 `WindowBuffer` + custom-0 `win.*` via `.insn` (`-D ISA_WIN`); E4 **PASS** (see [`window_isa.md`](../Piccolo/window_poc/window_isa.md)).  
**Experiment record:** [`../Piccolo/piccolo_experiments.md`](../Piccolo/piccolo_experiments.md) — configs, Piccolo diffs, cycle/stall tables.

---

## 0. Goal (simplified)

Part I: hybrid column–row window buffer keeps on-chip memory nearly flat as **P** grows.

Part II: put that buffer next to a RISC-V **CPU** as a **functional unit**, and feed it with a **parameterized host driver**.

```
tensor (row-major)
    →  stream_feed(T, H, W, K, P)     // C/C++ host driver (FILL / STEADY)
    →  __win_cfg / __win_put / __win_get
    →  win.cfg / win.put / win.get    // custom RISC-V insns
    →  Window FU (mkLine + mkMerge)
    →  CPU MAC on returned windows
```

**No compiler pass in v1.** No YAML legalizer, no MLIR stream dialect, no “pass-generated Baseline C.”  
The schedule lives in **`stream_feed`**. Intrinsics lower to **`win.*`**. Clang builtins are a **later polish**; first ship is **inline `.insn` / asm** behind the same `__win_*` API.

**Not in v1:** PyTorch, Linux, MAC inside the FU, fabric MMIO as the programming model.

---

## 1. Novelty

### 1.1 Split with Part I

| | Part I | Part II |
|---|--------|---------|
| Question | How much on-chip memory as **P** grows? | Does **P** become throughput when a **CPU** must feed the buffer? |
| Evidence | FPGA PPnR, BRAM/LUT | Piccolo cycles, stall counts, FU active fraction |
| Target | Buffer geometry / streaming policy | **ISA coupling + strip schedule** |

Low buffer cost is necessary but not sufficient. End-to-end wins need a feed that matches hybrid traversal.

### 1.2 What is novel (v1 claim)

1. **Window buffer as a RISC-V FU** with a small insn set (`win.cfg` / `win.put` / `win.get`), programmed via a thin C API (`__win_*`), **not** as a cache-line or fabric slave the programmer stores into.
2. **Strip protocol on a CPU datapath** — software emits vertical strips (FILL then STEADY); the FU returns windows; MAC stays on the CPU.
3. **Utilization story** — Part I efficiency drops on tiny maps; Part II shows that without a matching strip schedule (and with fill dominance), closeness to the core does not give utilization. Evidence: host `stream_feed` + counters, not a compiler pass.

### 1.3 What is not novelty

- Piccolo port / Verilator / SDK plumbing  
- Transpose/pack as an algorithm  
- Clang builtin plumbing / `.insn` stubs (engineering)  
- “MLIR / compiler pass for stream legalization” (out of v1)  
- Re-claiming Part I BRAM scaling  

### 1.4 Baselines

- **A** — software convolution, no window FU  
- **B** — window FU + parameterized `stream_feed` (intrinsics / `.insn`)

---

## 2. Shared contract

```
FILL:   for c in 0 .. W-1:  __win_put(column c, rows 0 .. K-2)
STEADY: for r0 = K-1, K-1+P, ...:
          for c in 0 .. W-1:
            __win_put(column c, rows r0 .. r0+P-1)
            __win_get(windows, P)
            cpu_mac(...)
```

Reference visit order: `testLine.bsv` `cpuLoad` + `lateral_load(r_c+i, c_c)`.

**Programming model:** `__win_*` → `win.*` → FU.  
**Physical seat:** FU near the core (Near_Mem-class).  
**Optional harness only:** accel0 MMIO that mirrors the same three ops — must not appear in the driver body.

---

## 3. Stages

```
0  freeze ISA + __win_* API
1  Piccolo decode → FU; __win_* via .insn (clang builtin later)
2  parity vs paper_code golden
3  counters / stalls
4  stream_feed (2D, then multi-slice transpose–pack)
5  Near_Mem-class placement polish
7  eval A vs B
8  paper §V–VIII
```

Critical path: **0 → 1 → 2 → 4 → 7**.

---

### Stage 0 — ISA + `__win_*` API

**Plan.** Define instructions and the C header. Software never names MMIO.

| Insn (mnemonic) | C API | Role |
|-----------------|-------|------|
| `win.cfg` | `__win_cfg(k, p, width)` | set K, P, I_c (shifts: cfg2 if needed) |
| `win.put` | `__win_put(strip, h)` | push column strip of height h |
| `win.get` | `__win_get(dst, p)` | read window/column group |
| `win.stat` | `__win_stat()` | ready / busy |

Encoding sketch: RISC-V **`custom-0`**. Freeze bits in `window_isa.md` when ready.

Wide strips: either **pointer + FU fetch** or **multi-beat `win.putw`**. Pick one.

```c
/* window_intrin.h */
void __win_cfg(int k, int p, int width);
void __win_put(const void *strip, int h);
void __win_get(void *dst, int p);
unsigned __win_stat(void);
```

**Done when:** signatures + encoding table frozen.

---

### Stage 1 — FU in Piccolo + fast software path

**Plan.**

1. Instantiate `mkLine` + `mkMerge` as the window FU.  
2. Decode `win.*` → FU.  
3. Implement `__win_*` with **inline `.insn` / asm** first.  
4. Optional later: Clang builtin + LLVM ISel to the same encoding (same C call sites).

```
instruction decode
    win.*     →  Window FU
    other mem →  D$ / fabric
```

**Done when:** one `(H,W,K,P)` ELF using `__win_*` matches Bluesim golden on `piccolo-run`.

---

### Stage 2 — Parity with `paper_code`

Same image `(i+1)*(j+1)%100`; subset of `experiment.sh` configs (e.g. 128, K∈{3,5}, P∈{8,16}).

**Done when:** agreed configs PASS.

---

### Stage 3 — Counters

FU or CSR: strips accepted, put/get stall cycles; plus `rdcycle`.

```
efficiency ≈ windows_emitted / (cycles × expected_windows_per_cycle)
```

**Done when:** one run logs strips, stalls, cycles.

---

### Stage 4 — Parameterized host driver (Baseline B)

**Plan.** One function owns the schedule:

```c
void stream_feed(const uint8_t *img, int H, int W, int K, int P) {
  __win_cfg(K, P, W);
  for (int c = 0; c < W; c++) {
    uint8_t s[16];
    for (int r = 0; r < K-1; r++) s[r] = img[r*W + c];
    __win_put(s, K-1);
  }
  for (int r0 = K-1; r0 + P <= H; r0 += P)
    for (int c = 0; c < W; c++) {
      uint8_t s[64];
      for (int i = 0; i < P; i++) s[i] = img[(r0+i)*W + c];
      __win_put(s, P);
      __win_get(windows, P);
      cpu_mac(windows, K, P);
    }
}
```

Then extend for `D>1` (transpose–pack / slice handoff from `architecture.tex`) and small maps for the utilization story.

x86: mock `__win_*` and unit-test strip order (see [`stream_pass_contract.md`](stream_pass_contract.md) for strip semantics — **ignore** any “compiler pass” wording there; use it as the **driver + mock** contract).

**Done when:** multi-slice and small-H×W runs exist; stall logs recorded.

---

### Stage 5 — FU placement

ISA is the interface. Physically keep the FU near the core so `win.put`/`win.get` are not fabric round-trips.

**Done when:** golden PASSes with decode→FU (not software MMIO loops).

---

### Stage 7 — Evaluate

```
A: software conv, no FU
B: FU + stream_feed

metrics: sim cycles, stalls, strips, analytic on-chip buffer bits vs P
workloads: 3×3..9×9, 256..2048, plus 14×14 / 13×13
```

**Done when:** A/B table filled.

---

### Stage 8 — Paper

| Paper § | Content |
|---------|---------|
| V | Feeding the buffer; FPGA efficiency → strip schedule |
| VI | RISC-V FU + `win.*` + `__win_*` |
| VII | Host `stream_feed` (parameterized driver) |
| VIII | SoC A vs B |

---

## 4. Where code lives (planned)

| Piece | Location |
|-------|----------|
| Window FU + decode | Piccolo |
| `window_intrin.h` + `.insn` stubs | `Piccolo/sdk/` (or `LineBuffer/stream_pass/`) |
| `stream_feed` | same |
| Clang builtin / ISel | **later**; not on critical path |
| This plan | `Window_Buffer_TACO_2027/part2_design.md` |

---

## 5. Open choices (defaults)

| Question | Default |
|----------|---------|
| Wide `win.put` | Pointer + FU fetch (or `win.putw` beats — freeze in Stage 0) |
| Intrinsic shipping | `.insn` first; Clang builtin later |
| MAC | CPU |
| ISA | Piccolo RV32, `custom-0` |
| Compiler pass | **Out of v1** |

---

## 6. Checklist

- [ ] Stage 0 ISA + `__win_*` frozen  
- [ ] Stage 1 FU decode + `.insn` `__win_*` + one golden  
- [ ] Stage 2 multi-config parity  
- [ ] Stage 3 counters  
- [ ] Stage 4 `stream_feed` (+ multi-slice / small maps)  
- [ ] Stage 5 Near_Mem-class placement  
- [ ] Stage 7 A/B evaluation  
- [ ] Stage 8 LaTeX §V–VIII  
- [ ] (Optional later) Clang builtin lowering  

---

## 7. Revision log

| Date | Change |
|------|--------|
| 2026-11-28 | First Part II design |
| 2026-11-28 | Stages + sketches; ISA FU; stream pass split out |
| 2026-11-28 | **Simplified:** no compiler pass in v1; novelty = FU + ISA + `stream_feed`; `.insn` before Clang |
