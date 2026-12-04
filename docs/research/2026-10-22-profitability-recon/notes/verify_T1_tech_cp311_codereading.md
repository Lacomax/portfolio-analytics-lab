# Verify T1_tech claim: cp311 binaries in the py3.12 tradebot env (lens: code-reading)

Claim under test (T1_tech section 4): the tradebot env (py 3.12.12) still holds cp311-only extension binaries for
scikit-learn 1.8.0 (69), cupy-cuda12x 13.6.0 (47+14+3), matplotlib 3.10.8 (8), pymoo (7), lxml, fontTools; that is the
real cause of the sklearn/matplotlib ImportErrors and of the dead --gpu path; CUDA_PATH is only a UserWarning; fix =
force-reinstall of those packages, 0 LOC (T1 note's literal command:
`pip install --force-reinstall --no-deps scikit-learn matplotlib cupy-cuda12x pymoo lxml fonttools`).

## VERDICT: WEAKENED
Causation and "CUDA_PATH is only a UserWarning" are confirmed. The documented recipe is wrong: T1's literal
`pip install --force-reinstall --no-deps scikit-learn matplotlib cupy-cuda12x pymoo lxml fonttools` misses hard
import-time deps that are cp311-only too (fastrlock for cupy, kiwisolver for matplotlib.pyplot, contourpy for
contour plots), so it would still leave `import cupy` and `import matplotlib.pyplot` failing. (A force-reinstall
WITH deps would pull them via Requires-Dist and very likely work, at the cost of numpy/scipy/pillow version drift.) pymoo/fontTools/tomli are listed as cp311-only (true) but are NOT broken
(pure-Python fallbacks). The cited dates are partly wrong.

Corrected claim: Since `conda install python=3.12` on 2026-04-17 (only numpy/pandas/pyarrow/yfinance/mypy were
rebuilt), 29 pip distributions in the tradebot env still ship only cp311 .pyd files, which py3.12 cannot load.
This causes the sklearn, matplotlib(.pyplot), cupy (and lxml.etree, torch, pydantic_core, regex, jiter, rpds, pyzmq,
grpcio) ImportErrors and makes --gpu / the CPCV GPU path silently fall back to NumPy. CUDA_PATH is not the
cause: the repo's init_gpu()/_setup_cuda_env() already wire the pip nvrtc/runtime DLLs, and the --gpu path uses
only NVRTC elementwise ops, so no CUDA toolkit or cuBLAS is needed. Fix is still 0 LOC, but the reinstall must
include at least fastrlock + kiwisolver (+ contourpy): e.g.
`pip install --force-reinstall --no-deps scikit-learn==1.8.0 matplotlib==3.10.8 contourpy==1.3.3 kiwisolver==1.4.9
cupy-cuda12x==13.6.0 fastrlock==0.8.3` (+ lxml, pymoo, fonttools for speed; ideally all 29 cp311 dists).
cp312 win_amd64 wheels exist on PyPI for all six pinned versions (checked via pypi JSON API).

## Scripts and outputs (all read-only; nothing installed or modified)
Dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/T1_tech/
- 01_count_cp311.sh: `find . -name '*.cp311-win_amd64.pyd' | cut -d/ -f2 | sort | uniq -c` in env site-packages + per-package cp311 vs cp312 sibling counts.
- 02_import_probe.py (-> 02_import_probe.out.txt): `tradebot/python.exe -I` imports of 35 modules, with warnings captured.
- 03_cupy_traceback.txt: full `import cupy` traceback (cause chain).
- 04_pe_imports.py (-> 04_pe_imports_cupy.txt, 04_pe_imports_backends.txt): own PE import-table parser (normal + delay-load) over cupy/cupy_backends/cupyx/fastrlock .pyd.
- 05_pymoo_smoke.py (-> 05_pymoo_smoke.out.txt): NSGA-III + MixedVariable* + das-dennis ref dirs (the optimizer's setup), 15 gens.
- Inline commands (bash): conda-meta/history grep; dist-info WHEEL Tag/INSTALLER/RECORD mtimes; `stat` of cited .pyd; RECORD grep mapping cp311 modules -> distributions; `curl https://pypi.org/pypi/<pkg>/<ver>/json` for cp312 win_amd64 wheels; non-isolated import test from repo cwd; ~/.cupy/kernel_cache listing; PowerShell CUDA_PATH (process/User/Machine) + toolkit dir + PATH check.

## Reproduced (claim holds)
1. EXTENSION_SUFFIXES (py 3.12.12) = ['.cp312-win_amd64.pyd', '.pyd'] -> cp311 .pyd are invisible to import.
2. Counts reproduce exactly: sklearn 69, cupy 47, cupy_backends 14, cupyx 3, matplotlib 8, pymoo 7, lxml 7,
   fontTools 6, tomli 4; total cp311 410, cp312 440. None of these has a single cp312 .pyd. WHEEL tags cp311-cp311-win_amd64.
3. Errors: sklearn `No module named 'sklearn.__check_build._check_build'`; matplotlib `cannot import name
   '_c_internal_utils'`; cupy original error `cannot import name 'core' from partially initialized module 'cupy._core'`
   (cp311 core.pyd) -> not a DLL/CUDA_PATH error. Same failures WITHOUT -I from the repo cwd (no user site, no
   PYTHONPATH, no .pth that could mask it).
4. CUDA_PATH message = `warnings.warn(...)` (UserWarning) at cupy/_environment.py:215, emitted before the failing import.
5. Origin: conda-meta/history: env created 2026-01-05 python=3.11; 2026-04-17 10:51 `conda install python=3.12`;
   numpy 2.4.4 / pandas 3.0.2 cp312 RECORDs at 2026-04-17 11:01. sklearn/matplotlib/cupy/... untouched since Jan-Feb.
6. NVRTC compilation worked before the upgrade, consistent with the pip nvrtc/runtime setup: ~/.cupy/kernel_cache
   has 40 cubins (4 on 2026-02-11, 36 on 2026-03-01), none after 2026-04-17. Env has pip nvidia-cuda-nvrtc-cu12
   12.9.86 / nvidia-cuda-runtime-cu12 12.9.79 / cccl (installed 2026-02-11). Toolkit absence is verified for the
   CURRENT state only: no `C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA`, CUDA_PATH unset at process/User/
   Machine scope, no nvcc (cannot prove what existed in Feb/Mar).

## Code paths traced (GPU)
- backtests/indicator_optimizer.py:77-116 init_gpu(): adds site-packages/nvidia/{cuda_nvrtc,cuda_runtime}/bin via
  os.add_dll_directory + PATH, then `import cupy`; any Exception -> `_xp = np`, return False; main (2593-2600)
  prints "WARNING: --gpu requested but CuPy not available, falling back to NumPy". => silent CPU fallback.
- backtests/gpu_kernels.py:248-305 _setup_cuda_env()/_ensure_cupy(): sets CUDA_PATH=nvidia/cuda_runtime itself, adds all
  nvidia/*/bin; RawKernel compile via NVRTC; except -> False.
- backtests/cpcv_parameter_optimizer.py:102-114 _init_gpu(): bare `import cupy`; ImportError -> CPU.
  backtests/cpcv_multi_portfolio.py:351,1484 call it unconditionally -> CPCV runs are also silently CPU-only now.
- Ops on the --gpu array module in indicator_optimizer.py: where 54, clip 13, abs 9, isnan 7, sign 5, maximum 5,
  minimum 4, zeros 3, asarray, asnumpy -> all NVRTC elementwise; no dot/matmul/linalg/random/fft (no cuBLAS/cuRAND/cuFFT).
- CuPy 13.6.0 loads cublas/curand/cusolver/cusparse lazily (cupy/cuda/__init__.py:48-64 __getattr__), cufft lazily
  (cupy/fft/_fft.py:63 inside a function), nvrtc via softlink (nvrtc.pyd has no hard DLL import; jitify.pyd does, but
  is lazy). PE scan: only libs/cublas, curand, cusolver, cusparse, cutensor, cudnn, cuda/cufft, cuda/jitify, cupyx/cusolver
  hard-import CUDA DLLs. => a cp312 cupy+fastrlock reinstall should be sufficient for the GPU path; no toolkit needed.
  (Inference from code + the Feb/Mar cubins, not executed: I did not install anything.)

## Where the claim is overstated / wrong
- Incomplete list: 31 non-~ top-level entries (29 distributions) are cp311-only: + contourpy, kiwisolver, fastrlock,
  torch, pydantic_core, regex, jiter, rpds-py, pyzmq, grpcio, pyyaml, wrapt, msgpack, yarl, multidict, frozenlist,
  propcache, markupsafe, coverage, debugpy, pywinpty (tomli owns the mypyc blob).
- Blocking deps omitted from the fix (all fail to import in the probe):
  * fastrlock: cupy METADATA `Requires-Dist: fastrlock>=0.5`; cupy/cuda/memory.cp311.pyd and pinned_memory.pyd embed
    the import string `fastrlock.rlock`; cupy/cuda/__init__.py:12 imports memory eagerly -> `import cupy` fails.
  * kiwisolver: pyplot.py:69 -> figure.py:52 -> layout_engine.py:27 -> _constrained_layout.py:56 -> _layoutgrid.py:20
    `import kiwisolver` -> `import matplotlib.pyplot` fails.
  * contourpy: contour.py:1303 imports lazily -> only contour/contourf calls fail.
  => the literal `--no-deps` fix leaves cupy and pyplot broken; without --no-deps pip would also force-reinstall
     numpy/scipy/pillow etc. (version drift risk in a pandas-3.0/numpy-2.4 env; cupy pins numpy<2.6).
- Not broken (pure-Python fallback): pymoo (NSGA-III mixed-variable smoke run OK in 0.16 s; load_function resolves to
  pymoo.functions.standard.*), fontTools (cu2qu COMPILED=False), tomli (_parser.py), yaml (__with_libyaml__=False),
  wrapt, msgpack (fallback), yarl/multidict/frozenlist/propcache/markupsafe, coverage (imports; C tracer unavailable).
- Dates: only sklearn/_check_build is 2026-01-05; cupy/_core/core.cp311 is 2026-01-27 20:34, matplotlib
  _c_internal_utils 2026-01-08 16:40.
- ~andas/~umpy/~yarrow... dirs: pip rollback leftovers, not importable ('~' names) -> cosmetic, not causal.
- Impact scope: no repo code (src, backtests, scripts, cli, tests) imports sklearn/matplotlib/lxml/torch/pydantic;
  the ImportErrors only hit ad-hoc research in this env. The GPU loss hits indicator_optimizer --gpu and CPCV runs (speed only).

## Guardrail check
- Broader grep `(import|from) (sklearn|matplotlib)` over all *.py in the repo (excluding archive/_Legacy): no hits.
- `git -C "<repo>" status --porcelain` at the end: EMPTY (exit 0). Nothing installed (no pip/conda), no GPU code executed.
