# AIDA agent – progress

## What is built

| Stage | File | Status |
|---|---|---|
| 1. Generate | `agent/generate.py` | done – "make the drilling time 5 seconds" changed exactly one line |
| 2. Text checks | in `agent/generate.py` | basic (starts with `PROGRAM PLC_PRG`, sections 5 and 6 unchanged) |
| 3. Build | `agent/codesys_build.py` (runs inside CODESYS) | done – 0 errors on generated code |
| 4. Simulate | `agent/codesys_simulate.py` (runs inside CODESYS) | done – full cycle PASS (2026-12-13) |
| Orchestrator, deploy, verify, GUI | – | open |

## Stage 4 – simulation by script

`agent/codesys_simulate.py`:
1. opens `Fischertechnik_SIM.project`, puts `agent/work/PLC_PRG.st` into `PLC_PRG`
2. switches the device to simulation mode and **checks it is on before login** (it must never log in to the real Pi)
3. builds; stops if there are compile errors
4. logs in to the simulation, starts, pulses `PLC_PRG.bStart`, waits for state 20
5. pulses `SIM_MACHINE.bPlacePiece`, reads `PLC_PRG.iState` every 50 ms
6. PASS if the states come in the order 20→30→35→40→50→60→65→70→90→95→96→97→100→110→20 within 60 s and never 900; FAIL otherwise (with `iFaultState` on a fault). A state too short to catch is only a warning.
7. stops, logs out, closes the project **without saving**
8. writes `agent/work/sim_result.txt`: line 1 `SIM=PASS|FAIL`, line 2 `REASON=...`, then the state table

`agent/codesys_sim_test.py` is the smaller first test (login, start, read iState 10 times).

### How to run

CODESYS must be closed. The 3-minute limit kills CODESYS if a hidden dialog hangs it.

```powershell
$p = Start-Process -PassThru -FilePath "C:\Program Files\CODESYS 3.5.22.40\CODESYS\Common\CODESYS.exe" -ArgumentList '--profile="CODESYS V3.5 SP22 Patch 4"', '--noUI', '--runscript="C:\Users\ajith\UNI\Project_automation\agent\codesys_simulate.py"'
if (-not $p.WaitForExit(180000)) { Stop-Process -Id $p.Id -Force; "TIMEOUT - CODESYS killed" }
Get-Content C:\Users\ajith\UNI\Project_automation\agent\work\sim_result.txt
```

### Test results (2026-12-13)

- `codesys_sim_test.py`: simulation on (checked), login, start OK; iState = `INT#0` (idle, before the 30 s start delay). Project file hash unchanged.
- `codesys_simulate.py` with the generated code (drilling time 5 s): **SIM=PASS**, 0 build errors, cycle 23.3 s, no state missed, no 900. Project file hash unchanged.

| State | lasted |
|---|---|
| 20 | 0.58 s |
| 30 | 2.03 s |
| 35 | 1.01 s |
| 40 | 1.02 s |
| 50 | 2.04 s |
| 60 | 3.06 s |
| 65 | 1.85 s |
| 70 | 1.02 s |
| 90 | 5.10 s (drilling, 5 s as requested) |
| 95 | 2.04 s |
| 96 | 0.84 s |
| 97 | 1.01 s |
| 100 | 0.62 s |
| 110 | 1.03 s |

One run (start, build, login, cycle, logout) takes about 1–1.5 minutes.

## Open problems

- The expected state path is a constant in `codesys_simulate.py`. If a request changes the sequence (e.g. skip milling), the orchestrator must pass a different expected path.
- iState is polled from outside (every 50 ms). States shorter than that could be missed (reported as a warning). If needed, `SIM_MACHINE` could record every state change itself.
- Warnings C139 / C351 from the build still exist (not blocking).
