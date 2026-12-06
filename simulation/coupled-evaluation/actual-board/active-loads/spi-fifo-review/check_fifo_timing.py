"""Audit observed FIFO starts/delivery/completion; never modifies runtime data."""
from pathlib import Path
import hashlib
import json
import re

HERE = Path(__file__).resolve().parent
RUN = HERE.parent/'runs/fifo-idle-wake-5000us-50us-trap'


def main():
    result = json.loads((RUN/'result.json').read_text())
    assert result['completed'] and not (RUN/'failure.json').exists()
    pending = None
    starts = completions = transfers = total_bytes = 0
    lateness = []
    durations = []
    failures = []
    for lineno, line in enumerate((RUN/'serial.log').open(errors='strict'), 1):
        start = re.search(r'\[spi2-timing\] fifo start=(\d+) due=(\d+) source_hz=(\d+) wire_clocks=(\d+)', line)
        complete = re.search(r'\[spi2-timing\] fifo complete=(\d+) due=(\d+)', line)
        transfer = re.search(r'\[spi2\] transfer tx=(\d+) rx=(\d+):', line)
        if start:
            starts += 1
            if pending is not None:
                failures.append([lineno, 'second start before completion'])
            s, d, hz, clocks = map(int, start.groups())
            pending = dict(start=s, due=d, hz=hz, clocks=clocks, transfers=0)
            expected = (clocks*240_000_000+hz-1)//hz
            if d-s != expected or hz != 80_000_000 or clocks <= 0:
                failures.append([lineno, 'bad source or duration', pending])
            durations.append(d-s)
        elif transfer:
            transfers += 1
            tx, rx = map(int, transfer.groups())
            total_bytes += tx
            if pending is None:
                failures.append([lineno, 'delivery without a timing start'])
            else:
                pending['transfers'] += 1
                # This actual application uses FIFO, full duplex, one data lane,
                # no hardware command/address/dummy phases, 10 MHz from PLL80.
                # Independent expected duration is bytes * 8 / 10 MHz.
                if tx != rx or pending['clocks'] != tx*8*8:
                    failures.append([lineno, 'unexpected actual-firmware transfer shape', tx, rx, pending])
        elif complete:
            completions += 1
            c, d = map(int, complete.groups())
            if pending is None or d != pending['due'] or pending['transfers'] != 1:
                failures.append([lineno, 'unmatched completion', pending])
            elif c < d:
                failures.append([lineno, 'completion before deadline', c, d])
            else:
                lateness.append(c-d)
            pending = None
    contract = json.loads((HERE/'contract.json').read_text())
    bridge_hash = hashlib.sha256((HERE/'bridge/target/release/pager-fifo-bridge').read_bytes()).hexdigest()
    checks = dict(no_protocol_failures=not failures, balanced=starts == transfers == completions,
                  no_unfinished_transfer=pending is None, exercised=starts > 15000,
                  run_binary_preserved=bridge_hash == contract['bridge_sha256'])
    report = dict(status='PASS' if all(checks.values()) else 'FAIL', checks=checks,
                  starts=starts, transfers=transfers, completions=completions, tx_bytes=total_bytes,
                  max_late_cpu_cycles=max(lateness, default=None),
                  min_duration_cpu_cycles=min(durations, default=None),
                  max_duration_cpu_cycles=max(durations, default=None),
                  simulated_cpu_hz=240_000_000, configured_spi_hz=10_000_000,
                  failures=failures, unfinished=pending,
                  scope='Whole-FIFO wire-duration floor and completion order only; no analog U8 edge or physical latency proof.')
    (HERE/'timing-verification.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps(report, indent=2))
    assert report['status'] == 'PASS'


if __name__ == '__main__':
    main()
