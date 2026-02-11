"""
GPU-Accelerated Bar Walk Kernel for CPCV Parameter Optimization
================================================================
Fused CUDA kernel where each GPU thread handles one parameter combo
and walks ALL bars sequentially, eliminating the Python bar loop.

Target: NVIDIA RTX 40-series (Ada Lovelace), CUDA compute 8.9, 8 GB VRAM.

Why a fused kernel (not drop-in CuPy):
  Arrays of 2,000-8,000 elements are too small for element-wise CuPy ops
  (kernel launch overhead > computation). The GPU win comes from fusing
  ALL exit checks into one kernel and eliminating 500-2000 Python iterations.

Usage:
    ctx = GpuFoldContext(closes, highs, lows, atr_values)
    results = ctx.bar_walk(
        start_bar=42, entry_price=100.0, entry_atr=2.5, is_long=True,
        stops=stops, targets=targets, trail_mults=trail_mults,
        partial_pcts=partial_pcts, breakeven_pcts=breakeven_pcts,
        tiered_t1_pcts=tiered_t1_pcts, max_hold_bars=max_hold_bars,
    )

Created: 2026-02-11
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

# Lazy CuPy import — only loaded when GPU is actually used
cp = None
_kernel = None

# Exit reason codes (must match EXIT_REASON_MAP in cpcv_parameter_optimizer.py)
# 0=none, 1=stop, 2=breakeven_stop, 3=trailing, 4=target, 5=end_of_fold, 6=time_exit

CUDA_BAR_WALK_KERNEL = r"""
extern "C" __global__
void bar_walk_kernel(
    // Shared price data (read-only, n_bars length)
    const double* __restrict__ closes,
    const double* __restrict__ highs,
    const double* __restrict__ lows,
    const double* __restrict__ atr_values,
    // Per-combo inputs (n_active length)
    const double* __restrict__ in_stops,
    const double* __restrict__ in_targets,
    const double* __restrict__ in_trail_mults,
    const double* __restrict__ in_partial_pcts,
    const double* __restrict__ in_breakeven_pcts,
    const double* __restrict__ in_tiered_t1_pcts,
    const double* __restrict__ in_max_hold_bars,
    // Scalar parameters
    int start_bar,
    int n_bars,
    double entry_price,
    double entry_atr,
    int is_long,
    double tiered_t2_pct,
    double tiered_t2_mult,
    double tiered_t1_mult,
    int n_active,
    // Per-combo outputs (n_active length)
    double* __restrict__ out_exit_prices,
    int* __restrict__ out_exit_bars,
    int* __restrict__ out_exit_reasons,
    double* __restrict__ out_partial_prices,
    int* __restrict__ out_partial_bars,
    double* __restrict__ out_remaining_pct
) {
    int tid = blockDim.x * blockIdx.x + threadIdx.x;
    if (tid >= n_active) return;

    // Load per-combo parameters into registers
    double stop = in_stops[tid];
    double target = in_targets[tid];
    double trail_mult = in_trail_mults[tid];
    double partial_pct = in_partial_pcts[tid];
    double breakeven_pct = in_breakeven_pcts[tid];
    double tiered_t1_pct = in_tiered_t1_pcts[tid];
    double max_hold = in_max_hold_bars[tid];

    // Local state (registers)
    double trailing_stop = 0.0;
    double high_water = entry_price;
    int at_breakeven = 0;
    int partial_done = 0;

    // Initialize outputs to "no exit"
    out_exit_prices[tid] = closes[n_bars - 1];  // default: end of fold
    out_exit_bars[tid] = n_bars - 1;
    out_exit_reasons[tid] = 5;  // end_of_fold
    out_partial_prices[tid] = -1.0;  // -1 = no partial
    out_partial_bars[tid] = -1;
    out_remaining_pct[tid] = 1.0;

    // Sequential bar walk
    for (int j = start_bar + 1; j < n_bars; j++) {
        double price = closes[j];
        double bar_high = highs[j];
        double bar_low = lows[j];

        // ATR with NaN fallback
        double curr_atr = atr_values[j];
        if (curr_atr != curr_atr || curr_atr <= 0.0) {  // NaN check: x != x
            curr_atr = entry_atr;
        }

        // --- Time exit (highest priority) ---
        int bars_held = j - start_bar;
        if ((double)bars_held >= max_hold) {
            out_exit_prices[tid] = price;
            out_exit_bars[tid] = j;
            out_exit_reasons[tid] = 6;
            return;
        }

        if (is_long) {
            // Update high-water mark
            if (bar_high > high_water) high_water = bar_high;

            double pnl_pct = (price - entry_price) / entry_price;
            double pnl_pct_100 = pnl_pct * 100.0;

            // --- Partial exit ---
            if (!partial_done && pnl_pct_100 >= partial_pct) {
                partial_done = 1;
                out_partial_prices[tid] = price;
                out_partial_bars[tid] = j;
                out_remaining_pct[tid] = 0.5;
            }

            // --- Stop loss ---
            if (bar_low <= stop) {
                out_exit_prices[tid] = stop;
                out_exit_bars[tid] = j;
                out_exit_reasons[tid] = at_breakeven ? 2 : 1;
                return;
            }

            // --- Trailing stop ---
            if (trailing_stop > 0.0 && bar_low <= trailing_stop) {
                out_exit_prices[tid] = trailing_stop;
                out_exit_bars[tid] = j;
                out_exit_reasons[tid] = 3;
                return;
            }

            // --- Target ---
            if (bar_high >= target) {
                out_exit_prices[tid] = target;
                out_exit_bars[tid] = j;
                out_exit_reasons[tid] = 4;
                return;
            }

            // --- Breakeven update ---
            if (!at_breakeven && pnl_pct >= breakeven_pct) {
                stop = entry_price;
                at_breakeven = 1;
            }

            // --- Trailing stop update with tiered tightening ---
            if (at_breakeven) {
                double eff_mult = trail_mult;
                if (pnl_pct_100 >= tiered_t2_pct) {
                    eff_mult = tiered_t2_mult;
                } else if (pnl_pct_100 >= tiered_t1_pct) {
                    eff_mult = tiered_t1_mult;
                }
                double new_trail = high_water - eff_mult * curr_atr;
                if (new_trail > trailing_stop) trailing_stop = new_trail;
                if (trailing_stop > stop) stop = trailing_stop;
            }

        } else {
            // SHORT direction
            // Update high-water mark (minimum for shorts)
            if (bar_low < high_water) high_water = bar_low;

            double pnl_pct = (entry_price - price) / entry_price;
            double pnl_pct_100 = pnl_pct * 100.0;

            // --- Partial exit ---
            if (!partial_done && pnl_pct_100 >= partial_pct) {
                partial_done = 1;
                out_partial_prices[tid] = price;
                out_partial_bars[tid] = j;
                out_remaining_pct[tid] = 0.5;
            }

            // --- Stop loss (shorts: bar_high >= stop) ---
            if (bar_high >= stop) {
                out_exit_prices[tid] = stop;
                out_exit_bars[tid] = j;
                out_exit_reasons[tid] = at_breakeven ? 2 : 1;
                return;
            }

            // --- Trailing stop (shorts: bar_high >= trailing) ---
            if (trailing_stop > 0.0 && bar_high >= trailing_stop) {
                out_exit_prices[tid] = trailing_stop;
                out_exit_bars[tid] = j;
                out_exit_reasons[tid] = 3;
                return;
            }

            // --- Target (shorts: bar_low <= target) ---
            if (bar_low <= target) {
                out_exit_prices[tid] = target;
                out_exit_bars[tid] = j;
                out_exit_reasons[tid] = 4;
                return;
            }

            // --- Breakeven ---
            if (!at_breakeven && pnl_pct >= breakeven_pct) {
                stop = entry_price;
                at_breakeven = 1;
            }

            // --- Trailing stop update (shorts) ---
            if (at_breakeven) {
                double eff_mult = trail_mult;
                if (pnl_pct_100 >= tiered_t2_pct) {
                    eff_mult = tiered_t2_mult;
                } else if (pnl_pct_100 >= tiered_t1_pct) {
                    eff_mult = tiered_t1_mult;
                }
                double new_trail = high_water + eff_mult * curr_atr;
                // For shorts: first trailing stop set directly, subsequent take min
                if (trailing_stop > 0.0) {
                    if (new_trail < trailing_stop) trailing_stop = new_trail;
                } else {
                    trailing_stop = new_trail;
                }
                if (trailing_stop < stop) stop = trailing_stop;
            }
        }
    }
    // If we reach here, end-of-fold defaults already set above
}
"""


def _setup_cuda_env():
    """Set up CUDA environment from pip-installed nvidia packages (Windows).

    CuPy needs CUDA_PATH and DLL directories to compile RawKernels.
    When CUDA Toolkit is not installed system-wide, the pip packages
    (nvidia-cuda-nvrtc-cu12, nvidia-cuda-runtime-cu12) provide the
    necessary DLLs in site-packages/nvidia/*/bin/.
    """
    import os
    import sys

    if sys.platform != "win32":
        return
    if os.environ.get("CUDA_PATH"):
        return  # User already set it

    nvidia_dir = os.path.join(sys.prefix, "Lib", "site-packages", "nvidia")
    if not os.path.isdir(nvidia_dir):
        return

    # Add DLL directories for each nvidia sub-package.
    # Both os.add_dll_directory (for ctypes) and PATH (for NVRTC builtins) are needed.
    path_additions = []
    for pkg in os.listdir(nvidia_dir):
        bin_dir = os.path.join(nvidia_dir, pkg, "bin")
        if os.path.isdir(bin_dir):
            try:
                os.add_dll_directory(bin_dir)
            except OSError:
                pass
            if bin_dir not in os.environ.get("PATH", ""):
                path_additions.append(bin_dir)
    if path_additions:
        os.environ["PATH"] = (
            os.pathsep.join(path_additions) + os.pathsep + os.environ.get("PATH", "")
        )

    # Set CUDA_PATH to cuda_runtime package (has include/ and lib/)
    runtime_dir = os.path.join(nvidia_dir, "cuda_runtime")
    if os.path.isdir(runtime_dir):
        os.environ["CUDA_PATH"] = runtime_dir


def _ensure_cupy():
    """Lazy-load CuPy and compile the kernel. Returns True if GPU ready."""
    global cp, _kernel
    if cp is not None and _kernel is not None:
        return True
    try:
        _setup_cuda_env()

        import cupy as _cp

        cp = _cp
        _kernel = cp.RawKernel(CUDA_BAR_WALK_KERNEL, "bar_walk_kernel")
        return True
    except (ImportError, Exception):
        return False


@dataclass
class BarWalkResult:
    """Results from GPU bar walk kernel."""

    exit_prices: np.ndarray  # float64 (n_active,)
    exit_bars: np.ndarray  # int32 (n_active,)
    exit_reasons: np.ndarray  # int32 (n_active,)
    partial_prices: np.ndarray  # float64 (n_active,) — -1.0 means no partial
    partial_bars: np.ndarray  # int32 (n_active,) — -1 means no partial
    remaining_pct: np.ndarray  # float64 (n_active,) — 1.0 or 0.5


class GpuFoldContext:
    """Manages GPU memory for one fold's price data.

    Upload fold OHLC+ATR once, reuse for all signals in the fold.
    Each call to bar_walk() transfers only per-signal parameters (~7 small arrays).
    """

    def __init__(
        self,
        closes: np.ndarray,
        highs: np.ndarray,
        lows: np.ndarray,
        atr_values: np.ndarray,
    ):
        if not _ensure_cupy():
            raise RuntimeError("CuPy not available")

        self.n_bars = len(closes)
        # Upload price data to GPU (stays resident for all signals in fold)
        self.d_closes = cp.asarray(closes.astype(np.float64), dtype=cp.float64)
        self.d_highs = cp.asarray(highs.astype(np.float64), dtype=cp.float64)
        self.d_lows = cp.asarray(lows.astype(np.float64), dtype=cp.float64)
        self.d_atr = cp.asarray(atr_values.astype(np.float64), dtype=cp.float64)

    def bar_walk(
        self,
        start_bar: int,
        entry_price: float,
        entry_atr: float,
        is_long: bool,
        stops: np.ndarray,
        targets: np.ndarray,
        trail_mults: np.ndarray,
        partial_pcts: np.ndarray,
        breakeven_pcts: np.ndarray,
        tiered_t1_pcts: np.ndarray,
        max_hold_bars: np.ndarray,
        tiered_t2_pct: float,
        tiered_t2_mult: float,
        tiered_t1_mult: float,
    ) -> BarWalkResult:
        """Launch GPU kernel to walk all bars for all active parameter combos.

        Args:
            start_bar: Entry bar index.
            entry_price: Entry price for this signal.
            entry_atr: ATR at entry (fallback for NaN bars).
            is_long: True for long, False for short.
            stops: Initial stop prices (n_active,).
            targets: Target prices (n_active,).
            trail_mults: Trailing stop ATR multipliers (n_active,).
            partial_pcts: Partial exit profit thresholds in % (n_active,).
            breakeven_pcts: Breakeven thresholds as fractions (n_active,).
            tiered_t1_pcts: Tier1 trailing threshold in % (n_active,).
            max_hold_bars: Max bars to hold before time exit (n_active,).
            tiered_t2_pct: Tier2 trailing threshold in % (scalar).
            tiered_t2_mult: Tier2 trailing ATR multiplier (scalar).
            tiered_t1_mult: Tier1 trailing ATR multiplier (scalar).

        Returns:
            BarWalkResult with exit prices, bars, reasons, partial info.
        """
        n_active = len(stops)

        # Transfer per-signal arrays to GPU
        d_stops = cp.asarray(stops, dtype=cp.float64)
        d_targets = cp.asarray(targets, dtype=cp.float64)
        d_trail_mults = cp.asarray(trail_mults, dtype=cp.float64)
        d_partial_pcts = cp.asarray(partial_pcts, dtype=cp.float64)
        d_breakeven_pcts = cp.asarray(breakeven_pcts, dtype=cp.float64)
        d_tiered_t1_pcts = cp.asarray(tiered_t1_pcts, dtype=cp.float64)
        d_max_hold_bars = cp.asarray(max_hold_bars, dtype=cp.float64)

        # Allocate output arrays on GPU
        d_exit_prices = cp.empty(n_active, dtype=cp.float64)
        d_exit_bars = cp.empty(n_active, dtype=cp.int32)
        d_exit_reasons = cp.empty(n_active, dtype=cp.int32)
        d_partial_prices = cp.empty(n_active, dtype=cp.float64)
        d_partial_bars = cp.empty(n_active, dtype=cp.int32)
        d_remaining_pct = cp.empty(n_active, dtype=cp.float64)

        # Launch kernel: 256 threads per block
        block_size = 256
        grid_size = (n_active + block_size - 1) // block_size

        _kernel(
            (grid_size,),
            (block_size,),
            (
                self.d_closes,
                self.d_highs,
                self.d_lows,
                self.d_atr,
                d_stops,
                d_targets,
                d_trail_mults,
                d_partial_pcts,
                d_breakeven_pcts,
                d_tiered_t1_pcts,
                d_max_hold_bars,
                np.int32(start_bar),
                np.int32(self.n_bars),
                np.float64(entry_price),
                np.float64(entry_atr),
                np.int32(1 if is_long else 0),
                np.float64(tiered_t2_pct),
                np.float64(tiered_t2_mult),
                np.float64(tiered_t1_mult),
                np.int32(n_active),
                d_exit_prices,
                d_exit_bars,
                d_exit_reasons,
                d_partial_prices,
                d_partial_bars,
                d_remaining_pct,
            ),
        )

        # Transfer results back to CPU
        exit_prices = cp.asnumpy(d_exit_prices)
        exit_bars = cp.asnumpy(d_exit_bars)
        exit_reasons = cp.asnumpy(d_exit_reasons)
        partial_prices = cp.asnumpy(d_partial_prices)
        partial_bars = cp.asnumpy(d_partial_bars)
        remaining_pct = cp.asnumpy(d_remaining_pct)

        # Convert partial_prices sentinel: -1.0 → NaN (matches numpy convention)
        partial_prices[partial_prices < 0] = np.nan
        # Convert exit_bars and partial_bars to int64 (match numpy path)
        exit_bars = exit_bars.astype(np.int64)
        partial_bars = partial_bars.astype(np.int64)
        # Convert exit_reasons to int8 (match numpy path)
        exit_reasons = exit_reasons.astype(np.int8)

        return BarWalkResult(
            exit_prices=exit_prices,
            exit_bars=exit_bars,
            exit_reasons=exit_reasons,
            partial_prices=partial_prices,
            partial_bars=partial_bars,
            remaining_pct=remaining_pct,
        )

    def __del__(self):
        """Free GPU memory."""
        for attr in ("d_closes", "d_highs", "d_lows", "d_atr"):
            if hasattr(self, attr):
                delattr(self, attr)


# GPU availability threshold: below this many active combos,
# numpy is faster than kernel launch overhead
GPU_MIN_ACTIVE = 64
