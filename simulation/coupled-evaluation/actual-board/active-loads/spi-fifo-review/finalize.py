"""Assemble the completed study receipt; refuses incomplete benchmark evidence."""
from pathlib import Path
import hashlib
import json
import statistics
import subprocess

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[4]
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    functional=json.loads((HERE/'verification.json').read_text())
    timing=json.loads((HERE/'timing-verification.json').read_text())
    partial=json.loads((HERE/'default-mode-partial.json').read_text())
    pocket=json.loads((HERE/'pocket-followup/verification.json').read_text())
    assert functional['passed']==functional['total']==29
    assert timing['status']=='PASS' and pocket['status']=='PASS'
    checks=partial['results']
    item=pocket['results']['pocket-tank']
    checks['pocket-tank']=dict(samples=len(item['samples']),exact_stdout=item['exact_work_and_stdout'],
                              exact_execution=item['exact_work_and_stdout'],median_user_s=item['median_user_s'],
                              candidate_over_base=item['candidate_over_base'])
    assert all(c['samples']==6 and c['exact_stdout'] and c['exact_execution'] for c in checks.values())
    sources=['esp32s3/src/bus.rs','esp32s3/src/bus/dma.rs','esp32s3/src/bus/tests.rs']
    diff=subprocess.check_output(['git','diff','--',*sources],cwd=HERE/'engine')
    assert diff==(HERE/'implementation-before-run.diff').read_bytes()
    protected=json.loads((HERE/'protected-before.json').read_text())
    original=json.loads((HERE/'original-input-preservation.json').read_text())['source_sha256']
    for name,mapping in [('protected',protected),('original-inputs',original)]:
        bad=[p for p,h in mapping.items() if not (ROOT/p).is_file() or sha(ROOT/p)!=h]
        assert not bad,(name,bad)
    summary=dict(status='LIMITED_FUNCTIONAL_AND_DEFAULT_MODE_CHECKS_PASS', full_electrical_qualification=False,
                 production_or_print_release=False, base_commit='357b0e542dfe97d4c62ec4a15c01c4969164448c',
                 functional={k:v for k,v in functional.items() if k not in ['checks','protected_sha256']},
                 timing=timing,default_mode=checks,source_hashes={p:sha(HERE/'engine'/p) for p in sources},
                 implementation_diff_sha256=sha(HERE/'implementation-before-run.diff'),
                 bridge_sha256=sha(HERE/'bridge/target/release/pager-fifo-bridge'),
                 protected_files_verified=len(protected),original_inputs_verified=len(original),
                 unit_tests={'esp32s3':155,'esp-periph':127},
                 native_clippy='Exit 0 with -D warnings; separate pre-existing Cargo manifest unused-dependency warning retained',
                 benchmark_conditions='Three alternating pairs of 30 simulated seconds each. Shared Mac, substantial timing variation. First hello sample overlaps plot rendering; Pocket Tank followup overlaps short U8 model diagnostics. No samples dropped and no speed claim.',
                 negative_evidence='Initial Clippy absent; initial Pocket Tank wrapper timed out at 240s while child continued to completion. Partial hashes differ from final logs; rejected timing sample. Child verified stopped. Corrected process-group watchdog uses 600s on unchanged workload.',
                 unrun_checks='Full workspace test suite and WASM/CI release checks not claimed; no PR/public release.',
                 next_requirement='Qualify actual U8/panel bit-level electrical path; duration correction alone is insufficient.')
    (HERE/'review.json').write_text(json.dumps(summary,indent=2)+'\n')
    table='\n'.join(f"  {name}: base {c['median_user_s']['base']:.2f} s, candidate {c['median_user_s']['candidate']:.2f} s; exact output and execution, six samples." for name,c in checks.items())
    p=HERE/'REVIEW.txt';s=p.read_text()
    start=s.index('Default-mode benchmark details')
    end=s.index('\nREPRODUCTION AND EVIDENCE',start)
    s=s[:start]+('Default-mode regression comparison completed on all four workloads. Each has\nthree alternating pairs of 30 simulated seconds. Console bytes, instruction and\ncycle counts, exceptions and interrupts match exactly in every completed sample.\nMedian host user CPU time:\n'+table+'\n\nThe initial Pocket Tank attempt hit the 240 s wrapper timeout; its child kept\nrunning and completed in 271.8 s. That sample is rejected: logs changed after\ninitial hashes and wrapper CPU time is absent. The process was verified stopped.\nThe corrected harness owns/kills a separate process group before hashing logs.\nAll six repeat samples completed the same workload under a 600 s limit. The\nfailed attempt and harness are retained. No simulation duration was shortened.\n\nShared-Mac timing is variable, including a C6 outlier. The first S3 hello sample\noverlapped plot rendering; Pocket Tank followup overlapped short U8 diagnostic\nruns. No sample was discarded. These are not a speed guarantee.\n')+s[end:]
    p.write_text(s)
    receipt=HERE/'engine/docs/evidence/pager-spi-fifo'
    receipt.mkdir(exist_ok=True)
    (receipt/'receipt.json').write_text(json.dumps(summary,indent=2)+'\n')
    (receipt/'README.md').write_text('''# S3 CPU FIFO completion timing — local evaluation

Base: `357b0e542dfe97d4c62ec4a15c01c4969164448c`. Related: EX056 and EX201.
Unlike the earlier TE/DMA work, this correction delays ordinary SPI2 CPU FIFO
completion using the existing phase/divider calculation and opt-in `spi2_timing`.
It keeps busy, received data and completion IRQ pending until the wire deadline.
It changes no application firmware and adds no alternate CPU or board fixture.

The paired runtime was an unchanged pager application, actual power/key nets
including U4, existing limited IC models and an authenticated local HTTPS backend.
Its 29 functional checks pass. This does not qualify all those models, analog U8
edges, real Wi-Fi latency or battery life. Entire FIFO buffers still reach the
display at completion. Dynamic clock gating, CS/pad delays and analog timing are
outside the contract.

155 S3 unit tests and 127 peripheral unit tests pass. Native workspace Clippy
exits successfully with `-D warnings`; Cargo separately emits its pre-existing
unused `esp32sim-wasm-jit` manifest dependency warning. Full WASM/CI release checks
were not run, and no public release or PR is claimed.

`receipt.json` contains revisions, source/artifact hashes, observed counts,
deadlines, equal-work output comparisons, median CPU times and limitations.
Raw traces and test secrets remain outside this upstream checkout in the local
pager study. Only non-secret result metadata is copied here. The full local
study retains command contracts, original failed attempts, binary/input hashes,
verifiers and actual SPI frame bytes. The first timeout was a harness failure,
not an accepted performance sample. Its unowned child finished after the wrapper;
the followup fixes process-group cleanup and retains the same workload.

Native unit commands: `cargo test --release --offline -p esp32s3 --lib` and
`cargo test --release --offline -p esp-periph --lib`. Native lint command:
`cargo clippy --workspace --all-targets --offline --locked -- -D warnings`.
All benchmark commands, pinned input files and toolchain configuration are in
the local study's `feature-off/contract.json` and `pocket-followup/contract.json`.
No assertion of negligible host overhead follows from noisy shared-host samples.
''')
    catalog=HERE/'engine/docs/experiments.md';text=catalog.read_text();lines=text.splitlines()
    row='| <a id="ex269"></a>EX269 | **Opt-in S3 SPI2 CPU FIFO wire-duration floor**<br>USR busy; receive/completion IRQ deadline; clock/payload snapshot | Local functional checks pass; analog qualification incomplete | Related [EX056](#ex056)/[EX201](#ex201); materially different ordinary CPU FIFO path, previously instantaneous even with `spi2_timing`. Base `357b0e542dfe97d4c62ec4a15c01c4969164448c`. 155 S3 and 127 peripheral tests; 29 actual-application/limited-circuit checks. 126,748 FIFO completions, none early; observed maximum lateness 54 CPU cycles. Default-mode S3/C3/C6 hello and Pocket Tank output/execution exact in three alternating pairs each. | Isolated local worktree; original unchanged. Whole-buffer delivery, no analog U8 path or silicon timing calibration. Initial benchmark watchdog failure retained and repaired; shared-host CPU timing is noisy. [Receipt and limitations](evidence/pager-spi-fifo/README.md). |'
    if any('<a id="ex269">' in l for l in lines):
        lines=[row if '<a id="ex269">' in l else l for l in lines]
    else:
        i=max(i for i,l in enumerate(lines) if l.startswith('| <a id="ex'))
        lines.insert(i+1,row)
    catalog.write_text('\n'.join(lines)+'\n')
    print(json.dumps({k:summary[k] for k in ['status','default_mode','protected_files_verified','original_inputs_verified']},indent=2))


if __name__=='__main__':
    main()
