# Journal paper design (living document)

Working title: **A Scalable Window Generator with Low On-Chip Memory Footprint** (+ RISC-V / compiler extension).

Sources: `paper.tex` and inputs (`architecture.tex`, `overview.tex`, `experiments.tex`, …); BSV in `FPGA_2024/LineBuffer/paper_code/`; Piccolo integration in `processor/Piccolo/`.

---

## 1. One-sentence thesis (unifying Part I + Part II)

**Low on-chip-memory window generation only wins end-to-end if the *stream schedule* matches the hardware’s hybrid column–row traversal; manual host packing underfeeds the buffer and wastes parallelism. We contribute (1) the generator + FPGA proof that memory scales ~independently of parallelism *P*, and (2) a compiler-scheduled stream for RISC-V SoCs that keeps the buffer in steady state and raises pipeline utilization (especially on small feature maps).**

Use this in the introduction and conclusion so the journal does not read as “FPGA paper + Piccolo appendix.”

---

## 2. What is already strong (Part I — keep largely as-is)

### 2.1 Architectural innovation

| Idea | Summary |
|------|---------|
| **Hybrid column–row streaming** | Stream *P*-wide **column strips** in **horizontal sweeps**; buffer only **vertical overlap** `(K−1)×d`, not `(K−1)` full rows of width `P×d`. |
| **Memory module** | Per-column circular store; fill phase + steady state; barrel shift + aggregate vectors of length `(K−1+P)`. |
| **Combiner (SHOR tree)** | Shift-and-OR hierarchy; runtime **K** via kernel register; outputs parallel column/window data for **P** lanes. |
| **Host streaming** | Transpose–pack; slice interleaving; **`H % P ≠ 0`** via shifter reconfig. |

**Core scaling claim:** BRAM (on-chip memory) decoupled from **P** — narrow-deep buffer vs row-major wide-shallow replication (cf. Stitt et al.).

### 2.2 FPGA evaluation (synthesis + runtime)

- Vivado PPnR on Virtex-7 690T; ~250 MHz (≤64), >200 MHz at P=512 for 3×3 case.
- **BRAM:** e.g. 9×9 @ P=512 — **15 vs 1133** BRAM (~75×); strong at smaller K too.
- **LUT/FF:** modest overhead at small P; can beat reference at large P and K.
- **Conv + replication:** near-linear speedup until **host/PCIe bandwidth** saturates (~P=32–64).
- **Pipeline efficiency table:** high on large images; **drops ~71–73%** on small CNN layers (AlexNet Conv3, VGG Conv5_3) — **motivation for Part II**.

### 2.3 BSV ↔ paper mapping

| Paper | Code |
|-------|------|
| Memory module | `linebuffer.bsv` (`mkLine`) |
| Combiner + coax | `merger.bsv` (`mkMerge`) |
| Top demo (MAC trees) | `hardware.bsv` |
| Params (P, K, widths) | `params.bsvh` |

---

## 3. Journal structure (recommended section flow)

| § | Content | Status |
|---|---------|--------|
| **I** | Introduction + FPGA resource scaling motivation | Draft exists |
| **II** | Related work (line buffers, compilers, stencil reuse) | Draft exists |
| **III** | Architecture (overview + memory + combiner + host interface) | Draft exists |
| **IV** | FPGA experiments (BRAM, freq, conv scaling, pipeline efficiency) | Draft exists |
| **V** | **Problem: feeding the buffer** (host bottleneck, utilization gaps) | **Expand** — link to efficiency table + PCIe limits |
| **VI** | **RISC-V SoC integration** (Piccolo + window unit placement) | **New** |
| **VII** | **Compiler / stream programming model** (MLIR or dedicated ops) | **New** |
| **VIII** | **SoC evaluation** (compiler-generated streams, conv benchmarks) | **New** |
| **IX** | Discussion, limitations, future work | **New** |
| **X** | Conclusion | Revise to unified thesis |

---

## 4. Part II narrative: host bottleneck → compiler

### 4.1 Observations already in the paper

- Window generator assumes a **very specific strip stream** (fill vs steady, alignment, `H % P`).
- **CPU host** does transpose–pack and PCIe push (FPGA setup); this is **easy to get wrong** and **hard to keep full rate**.
- End-to-end speedup **stalls when bandwidth exhausts** (replication fig).
- **Pipeline efficiency** falls on **small spatial maps** (short streams, warm-up dominates) — compiler/scheduling angle.

### 4.2 Claim for the compiler (must be concrete)

Not: “we use MLIR.”

Instead: **a stream schedule IR** that legalizes layouts and phases so the FU runs in **steady state** maximum fraction of cycles.

**Candidate compiler contributions (name these in the paper):**

1. **Stream layout legalization** — derive transpose–pack / interleave from tensor layout (matches `architecture.tex` host §).
2. **Phase scheduling** — explicit **FILL** vs **STEADY** loops aligned with `linebuffer.bsv` (`tag`, `cx0`, `loop_over`, `P` vs `K` cases).
3. **Prefetch / double-buffering of strips** — overlap CPU (or DMA) preparation with FU consumption (hide host latency).
4. **Utilization-aware tiling** — for small H/W, pick **P** or tile sizes so steady-state dominates (target 71–73% → higher).

Optional: **resource model** at compile time — given on-chip SRAM budget **S**, max legal **P** with buffer cost ≈ `I_c·(K−1)·d` (same math as FPGA BRAM section, different technology).

### 4.3 Programming interface (HW–SW contract)

Document 1:1 mapping to BSV:

- `configure(ix, tx, shifts, a, ax, m, width)` — Line + Merge
- `put` / `get` / `get_0…` — strips in, windows/columns out
- Registers: kernel **K**, image/slice width **I_c**, parallelism **P**, element width **d**

Compiler lowers high-level ops to this contract (MMIO or thin custom insns + DMA).

---

## 5. RISC-V / Piccolo integration

### 5.1 Placement options (pick one primary for the paper)

| Option | Description | Paper fit |
|--------|-------------|-----------|
| **A. AXI accelerator** | Window engine at SoC slave (e.g. `accel0` @ `0xC000_2000`); CPU or DMA feeds strips | **Recommended v1** — minimal Near_Mem surgery |
| **B. Memory-side stream buffer** | Between fabric and DRAM / beside D$ | Stronger microarch claim; more RTL |
| **C. TCM-style near memory** | Piccolo `Near_Mem` TCM alternative | Thematic fit if buffer SRAM is dedicated |

**Piccolo context:** L1 I$/D$ are tiny (4 KiB); `Mem_Model` is behavioral DRAM. Journal metrics shift from **BRAM blocks** to **dedicated buffer SRAM bits**, **memory traffic**, and **cycle-accurate utilization**.

### 5.2 Evaluation platform

- **Primary:** Piccolo Verilator + `sdk/` (bare-metal ELF, UART, `tohost`).
- **Optional:** Keep FPGA+PCIe as **deployment A**; Piccolo as **architecturally faithful CPU study**.
- Do **not** require full Linux / Torch runtime for v1.

### 5.3 Workspace pointers

- Piccolo: `processor/Piccolo/`
- SDK: `processor/Piccolo/sdk/` (`piccolo-clang`, `piccolo-run`)
- Toooba (optional, outside workspace): `~/Tooba`

---

## 6. MLIR / lowering pipeline (sketch)

```
linalg / TOSA / stencil conv (high level)
    → tiling + stream legalization (layout, P, I_c, K)
    → stream.schedule (FILL / STEADY / FLUSH)
    → stream.lower.piccolo (MMIO + driver + optional intrinsics)
    → LLVM (riscv32/64-unknown-elf) for prologue, epilogue, reductions
```

**Split:**

- **O_window** → window FU + stream ops
- **O_compute** → LLVM (MAC, remainder loops) unless fused on same accelerator

Dialect ops (working names — refine later):

- `stream.configure`, `stream.bind_tensor`, `stream.push_strip`, `window.consume_column` / `consume_kxk`

---

## 7. Evaluation plan (Part II)

### 7.1 Baselines

| ID | Baseline |
|----|----------|
| **A** | Piccolo software convolution (no window FU) |
| **B** | Hand-written host schedule port (current transpose–pack logic) |
| **C** | (Optional) Row-major on-chip buffer model scaled with **P** — memory pressure reference |

### 7.2 Metrics

- End-to-end **simulation cycles** (Piccolo)
- **FU active cycles / total** (extend FPGA “pipeline efficiency” to SoC)
- **Stall events** (FIFO empty, waiting on strip)
- **On-chip buffer size (bits)** vs **P** (flat for hybrid vs rising for row-major)
- **Compiler vs hand** — same functional output (checksum)

### 7.3 Workloads

- Same family as FPGA section: 3×3 … 9×9, image sizes 256…2048, **plus** small CNN layers (14×14, 13×13) where efficiency dropped.

### 7.4 Speedup claim (defensible wording)

> Speedup from **(hybrid window buffer + compiler-generated stream)** vs **(CPU software stencil without FU)** and vs **(hand-scheduled stream)**.

Avoid claiming speedup from “MLIR” alone.

---

## 8. Novelty positioning (for reviewers)

| Contribution | Novel? | Notes |
|--------------|--------|-------|
| Hybrid traversal + memory ∝ not **P** + FPGA synth | **Yes** (with your tables) | Part I |
| SHOR combiner + host pack rules | **Yes** as engineering | Part I |
| Stream IR + schedules for this *specific* FU | **Yes if formalized** | Part II |
| “MLIR on Piccolo” | **No** | Implementation |
| Piccolo port | **Integration** | Valuable, not standalone novelty |
| vs ImaGen / D-SWIM / Chi | **Orthogonal** — you change traversal at HW; compiler **legalizes** it | Related work § |

**FPGA story:** BRAM packing, scalability.  
**CPU story:** on-chip SRAM budget + **keeping FU fed** + utilization on small tensors.

---

## 9. Risks and mitigations

| Risk | Mitigation |
|------|------------|
| Two papers glued together | Single thesis (§1); Part V bridges efficiency table → compiler |
| Compiler = transpose codegen only | List §4.2 transforms; measure stall reduction |
| PCIe host ≠ embedded RISC-V | Two platforms; same stream contract |
| Piccolo ≠ BRAM | Reframe metric to SRAM bits + cycles |
| Scope creep (full PyTorch) | Fixed conv/stencil suite via linalg/TOSA |

---

## 10. Open questions (update as we decide)

- [ ] Primary integration: **A** (AXI accel) vs **B** (memory-side)?
- [ ] MLIR: new `stream` dialect vs patterns on `linalg`?
- [ ] Target core: Piccolo RV32 default build vs RV64?
- [ ] MAC: on FU (FPGA) vs CPU (Piccolo) vs both?
- [ ] Journal target venue / page limit?
- [ ] One combined paper vs EuroPar conference + journal extension?

---

## 11. Milestone checklist (living)

### Part I (paper as-is)

- [ ] Finalize BRAM/LUT tables and Stitt baseline fairness footnote
- [ ] Kernel-agnostic vs per-(K,P) bitstream — one sentence in setup
- [ ] Pipeline efficiency → forward reference to Part V

### Part II (new work)

- [ ] BSV window FU wrapped for Piccolo SoC (sim)
- [ ] Stream IR spec (1–2 pages) ↔ `configure`/`put`/`get`
- [ ] MLIR prototype: one `conv2d` → stream lowering
- [ ] Piccolo benchmarks + baselines A/B
- [ ] Utilization / stall plots (especially small H×W)

### Writing

- [ ] New §V–VIII in LaTeX (or separate `.tex` inputs)
- [ ] Revise abstract for two-part thesis
- [ ] `paper_design.md` updated after each major decision

---

## 12. Tool inventory for Part II (as of 2026-11-28)

### Have (enough to start)

| Tool | Status |
|------|--------|
| `bsc` 2023.01 | Yes |
| Verilator 5.042 | Yes |
| Piccolo RV32 `exe_HW_sim` + `sdk/` | Yes |
| Window BSV (`linebuffer` / `merger`) | Yes (`FPGA_2024/LineBuffer/paper_code`) |
| Clang/LLD RISC-V (`llvm-src` 21.x) | Yes |
| Upstream `mlir-opt` + MLIR tree | Yes |
| Out-of-tree MLIR practice (`mlir-hello`) | Yes |

### Missing / not built yet (blockers for end-to-end)

| Item | Notes |
|------|--------|
| Window FU wired into Piccolo SoC | Main RTL integration work |
| Stream IR + lowering passes | Design in §6; implement via `mlir-hello`-style OOT or in-tree |
| Torch-MLIR (optional) | Not required for TACO v1 if `linalg`/hand MLIR is enough |
| Cycle counters / FU utilization hooks | Needed for §VIII metrics |
| RV64 Piccolo build (optional) | Only if targeting `riscv64` |

**Verdict:** toolchain is largely in place; **integration + compiler + evaluation code** is the gap, not missing compilers.

---

## 13. Revision log

| Date | Change |
|------|--------|
| 2026-11-27 | Initial `paper_design.md` from architecture + FPGA + Piccolo + compiler discussion |
| 2026-11-28 | Added §12 tool inventory for Part II |
| 2026-11-28 | Toooba moved out of `processor/` → `~/Tooba`; workspace is Piccolo-focused |

---

## 14. Quick links

- Paper TeX: `processor/Window_Buffer_TACO_2027/paper.tex`
- BSV: `/Users/ziaulchoudhury/FPGA_2024/LineBuffer/paper_code/`
- Piccolo SDK: `processor/Piccolo/sdk/README.md`
- Cursor rules: `processor/.cursor/rules/Piccolo.mdc`
- Toooba: `/Users/ziaulchoudhury/Tooba`
| 2026-11-28 | EuroPar_2026 removed; this doc moved into Window_Buffer_TACO_2027 working draft |
| 2026-11-28 | First-pass formatting: claims, cites, experiments baseline, keywords, host section |
