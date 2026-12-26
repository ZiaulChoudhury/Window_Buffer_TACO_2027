# ACM TACO Reviewer-Defense Notes (`Window_Buffer_TACO_2027`)

> **Standing Rule:** Whenever Ziaul and the assistant role-play between an ACM TACO reviewer and an author (in either role), all resulting Q&As, critiques, defenses, and edits always go into this file (`notes/taco_reviewer_defense_notes.md`), committed directly to `main` with no PR.

Living Q&A log of anticipated ACM TACO reviewer questions, vetted technical defenses, and target paper sections. New entries are appended here as questions arise so they can be folded directly into `introduction.tex`, `relatedWork.tex`, `experiments.tex`, and `Discussion/Limitations`.

---

## Q1: Why Piccolo RV32? Isn't Piccolo too simple or outdated?
- **Date:** 2026-12-21
- **Target sections:** Methodology / Experimental Setup, Discussion & Limitations
- **Reviewer critique:** A TACO reviewer will ask whether the speedups only appear because Piccolo is a 3-stage, scalar, in-order RV32 core with a 4 KiB direct-mapped, 1-outstanding L1 D$ and no SIMD/RVV—and whether a modern vector or out-of-order core (CVA6, BOOM, Vicuna) would erase the gains.
- **Paper-ready defense:**
  1. **Bluespec-native RTL vehicle:** Both Piccolo and our `mkLine`/`mkMerge` WindowBuffer are written in Bluespec SystemVerilog (BSV), enabling exact cycle-accurate Verilator RTL co-simulation and same-FPGA synthesis of the L1-adjacent integration without black-box wrappers or trace approximations.
  2. **Core-independent problem & conservative testbed:** The \(K^2\)-to-\(1\) 2D overlap re-read problem is fundamental to 1D cache hierarchies on any core. Moreover, Piccolo's narrow 32-bit scalar GPR actually *penalizes* our FU on the output drain (requiring 3 `win.get` instructions per 72-bit 3×3 window instead of 1 wide SIMD/RVV pop), making Piccolo a conservative testbed rather than an easy strawman.
  3. **Modern vector-core defense (`EXP-9`):** Explicitly pair Piccolo results with an RV32IMV / RVV software line-buffering comparison (Vicuna or LLVM RVV + Spike) quantifying VRF pressure, `vslide`/`vrgather` permute tax, and halo re-reads.

---

## Q2: Is Verilator RTL simulation sufficient for ACM TACO without taped-out silicon?
- **Date:** 2026-12-21
- **Target sections:** Experimental Methodology
- **Paper-ready defense:** Yes. Bluespec compiles the full `RV32ACIMU` Piccolo core, L1 cache/memory system, and Stage 2 `WindowBuffer` (`mkLine` + `mkMerge`) into Verilog RTL (`builds/RV32ACIMU_Piccolo_verilator`), which Verilator simulates cycle-accurately on real compiled RISC-V C binaries. Pairing cycle-accurate Verilator RTL simulation for performance with same-FPGA synthesis (`EXP-7`, `EXP-8`) for LUT/FF/BRAM/Fmax overhead is standard gold-standard methodology for ACM TACO.

---

## Q3: What are ACM TACO's page limits and submission rules?
- **Date:** 2026-12-21
- **Source:** Official ACM TACO Author Guidelines (`dl.acm.org/journal/taco/author-guidelines`)
- **Rules to enforce:**
  - **Initial submission:** **20 pages strict limit** in 7×10 ACM submission format (`acmart`), including text and figures, **excluding references**.
  - **Revised / Final camera-ready:** **25 pages hard cap**, **including references** (no option to buy extra pages).
  - **Mandatory first-page footnote:** Label as *"New Paper, Not an Extension of a Conference Paper"* (or *"Extension of Conference Paper"* documenting ≥30% new technical insights if extending a prior conference paper).

---

## Q4: Does *"A General-Purpose Window Buffer with Near-Constant Memory"* hold up as the paper title?
- **Date:** 2026-12-21
- **Target sections:** Title (`paper.tex`), Abstract (`abstract.tex`), Scope/Limitations
- **Paper-ready defense:**
  - **Verdict:** Yes—keep *"General-Purpose"* in the title, provided (1) `abstract.tex` immediately anchors it as **compute-agnostic 2D sliding-window formation for general-purpose processors** (covering both arbitrary C compute on streamed windows and integration at the CPU L1 boundary), (2) Evaluation empirically measures and reports the 6 strictly non-MAC generalized kernels (`E-4` / `EXP-5`), and (3) Limitations honestly bounds out loop-carried 2D recurrences (e.g., hardware integral images) that require output-to-input feedback.

---

## Q5: How airtight is the claim that fixed MAC / systolic datapaths cannot execute the 6 generalized kernels?
- **Date:** 2026-12-21
- **Target sections:** Related Work (`relatedWork.tex` §Systolic/MAC), Evaluation (`EXP-5`, `EXP-12`, `EXP-13`)
- **Confidence:** Strong architectural & practical argument (~90–95% airtight; not a mathematical impossibility theorem, since multi-pass ReLU/threshold hacks exist, but fixed MAC arrays genuinely fall back to the host CPU in practice).
- **Kernel-by-kernel justification & counterexample hygiene:**
  - **3×3 Median (19-CAS sort):** Airtight—compare-and-swap sorting has no hardware match in a MAC PE.
  - **Bilateral Filter:** Airtight—weights depend dynamically on `|x_i - x_c|` (range LUT + per-window normalization), breaking stationary-weight MAC reuse.
  - **Canny NMS:** Airtight—directional gradient branching (0°/45°/90°/135°) + 2-neighbor comparison cannot run on a lockstep MAC array.
  - **Local 3×3 Window Histogram:** Airtight—pixel values indirectly *index* accumulator bins (`hist[p]++`), a scatter-update structurally impossible on a MAC array. *(Lead with Histogram over SAD, since some image DSPs add native `abs-diff` modes.)*
  - **Census / LBP:** Strong—8 pairwise comparisons bit-packed into a descriptor still force host scalar/vector post-processing.
  - **Grayscale Morphology (erosion/dilation/top-hat) vs. Binary Hit-or-Miss:** *Counterexample check:* Binary 0/1 hit-or-miss can be encoded as a `+1/-1/0` dot product + threshold; frame morphology as **grayscale / multi-bit morphological operators** (min/max) to close that loophole.
  - **Linear filters excluded:** Box, Gaussian, Sobel, 1D FIR, and max-pool are excluded as non-MAC examples (fixed in PR #4 `relatedWork.tex` l.107, commit `0b9950a`).

---

## Q6: Does scalar `win.get` / `rl_flush_pend` merely move the bottleneck to the output side?
- **Date:** 2026-12-21
- **Target sections:** Architecture (`A-7`), Evaluation (`EXP-6`, `N-6d`), Discussion
- **Empirical anchor (E8 @ `934c130`, 16×16 `K=3, P=8`, 196 windows, cold/warm L1):**
  - `C_sw` = 8,336 / 8,508 · `C1` = 1,324 / 1,344 · `C2_dstart` = **407 / 356** (20.5× / 23.9× faster than `C_sw`, 3.25× / 3.78× faster than `C1`).
  - `C2_dstart_drain` (+196 scalar `win.stat(9)` pops) = **5,188 / 5,138** (~4,781 cycles = 92% in scalar drain).
- **Paper-ready defense:** Acknowledge this openly and separate the **RV32 32-bit GPR width ceiling** from the **Window-Buffer FU architecture** (`mkMerge` produces 8 windows/cycle = 576 active bits/cycle; `rl_flush_pend` serializes 8-to-1 only because stock RV32 Piccolo has 32-bit scalar `rd`). Pair scalar RV32 `3× win.get` numbers with a wide/streaming output consumer sensitivity study (`EXP-6` / `A-7`) showing the bottleneck disappears once the consumer port matches the window width.

---

## Q7: Does vertical-strip (hybrid column-row) feeding complicate the host streaming flow compared to row-major streaming?
- **Date:** 2026-12-22
- **Target sections:** Architecture (Ingress / System Contract), Evaluation, Discussion
- **Reviewer critique:** Standard images and tensors reside in row-major order in DRAM. Feeding a \(P\)-tall vertical strip moving horizontally requires touching \(P\) distinct rows per beat, which naively causes \(P\) strided memory accesses and complicates host streaming.
- **Paper-ready defense:**
  1. **Strip-blocked layout is standard:** Modern vision and tensor runtimes (TVM, Halide, YaConv, NCHWc) already pack tensors into blocked layouts. Storing strips contiguously as `[band][col][p]` makes FU intake unit-stride sequential 64-bit loads (`win.start`) with zero gather overhead.
  2. **Tiny local corner-turn for strictly row-major input:** If data must arrive strictly row-major, converting \(P\) rows into vertical strips is a local \(P \times P\) transpose—for \(P = 8\) (8-bit pixels), an ingress corner-turn buffer is only **64 bytes** of registers, or a one-time \(O(HW)\) DMA/software pack amortized across multi-stage pipelines.
  3. **Favorable architectural trade-off:** Trading a trivial \(O(P^2)\) local transpose (or strip-blocked layout) to reduce the \((K-1) \times I_c\) overlap SRAM bank count from \(O(P)\) to near-constant \(O(1)\) is a net hardware win.
  4. **Honest Evaluation contract:** Report both **strip-blocked input** (zero pack cost) and **cold row-major input** (including explicit software strip-packing overhead) so layout conversion is never hidden.
