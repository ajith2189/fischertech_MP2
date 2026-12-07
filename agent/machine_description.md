# Machine Description: fischertechnik Indexed Line (Taktstraße 96790)

This file describes the machine for the AI agent. The agent sends it to the AI with every request, because the AI cannot see the machine. Keep it up to date: when the program or the wiring changes, change this file in the same commit.

Status: checked against the real program on 2026-12-07 (task cycle time read from CODESYS, timing values and states unchanged).

---

## 1. System overview

| Part | Details |
|---|---|
| Engineering PC | Windows laptop, CODESYS V3.5 SP22 Patch 4, CODESYS Scripting 4.2, CODESYS PROFINET 4.8.1, CODESYS Trace 4.4 |
| PLC | Raspberry Pi 4, CODESYS Control for Raspberry Pi 64 SL, hostname `mp2` |
| Laptop ↔ Pi | Wi-Fi (`wlan0`). The Pi's Wi-Fi address can change after a reboot. |
| Pi ↔ coupler | Ethernet (`eth0`), Pi `192.168.2.10`, mask `255.255.255.0` |
| Fieldbus | PROFINET. The Pi is the IO-Controller. |
| Coupler | Phoenix Contact IL PN BK DI8 DO4 2TX-PAC, IP `192.168.2.85`, station name `IL-PN-BK-2TX` |
| I/O modules | Built-in DI8 and DO4 on the coupler, DO16 (slot 4), DI16 (slot 5) |
| Machine | fischertechnik indexed line with milling and drilling station, 24 V |
| Project file | `source_code/Fischertechnik_Pi_Test.project` |
| Program objects | `PLC_PRG` (main program), `GVL_IO` (I/O bytes) |
| Task cycle time | Cyclic task, interval 4 ms: `PLC_PRG` runs once every 4 ms |

## 2. Material flow

A workpiece moves through the stations in this order:

```
Loading station (LB_Load)
  → feed belt (qFeed)
  → slider 1 light barrier (LB_S1), at the end of the feed belt
  → slider 1 pushes the piece across onto the milling belt
  → milling belt (qBeltMill), milling station in the MIDDLE of this belt (LB_Mill)
  → milling belt hands the piece on to the drilling belt
  → drilling belt (qBeltDrill), drilling station (LB_Drill)
  → drilling belt carries the piece to its end, where slider 2 sits (no sensor here)
  → slider 2 pushes the piece onto the exit belt
  → exit belt (qBeltExit), exit light barrier (LB_Exit)
  → piece leaves the machine
```

Only one workpiece is in the machine at a time.

## 3. Inputs

All light barriers read 1 when the beam is free. The program inverts them (`cInvLB = TRUE`), so in the code `bLB_... = TRUE` means **blocked** (a piece is there). Push-buttons read 1 when pressed (`cInvBtn = FALSE`).

| No. | Variable in PLC_PRG | Source bit | Coupler LED | Meaning |
|---|---|---|---|---|
| I1 | `bS1Front` | `GVL_IO.byBK_In.0` | IN1 | Slider 1 front end button (TRUE = pressed) |
| I2 | `bS1Rear` | `GVL_IO.byBK_In.1` | IN2 | Slider 1 rear end button |
| I3 | `bS2Front` | `GVL_IO.byBK_In.2` | IN3 | Slider 2 front end button |
| I4 | `bS2Rear` | `GVL_IO.byBK_In.3` | IN4 | Slider 2 rear end button |
| I5 | `bLB_S1` | `GVL_IO.byBK_In.4` | IN5 | Light barrier at slider 1 (TRUE = blocked) |
| I6 | `bLB_Mill` | `GVL_IO.byBK_In.5` | IN6 | Light barrier at the milling station |
| I7 | `bLB_Load` | `GVL_IO.byBK_In.6` | IN7 | Light barrier at the loading station |
| I8 | `bLB_Drill` | `GVL_IO.byBK_In.7` | IN8 | Light barrier at the drilling station |
| I9 | `bLB_Exit` | `GVL_IO.byDI16_1.0` | first LED on DI16 | Light barrier at the exit |

## 4. Outputs

| No. | Variable in PLC_PRG | Target bit | Meaning | Manual switch |
|---|---|---|---|---|
| Q1 | `qS1Fwd` | `GVL_IO.byBK_Out.0` | Slider 1 forward | `xMan[2]` |
| Q2 | `qS1Back` | `GVL_IO.byBK_Out.1` | Slider 1 backward | `xMan[1]` |
| Q3 | `qS2Fwd` | `GVL_IO.byBK_Out.2` | Slider 2 forward | `xMan[4]` |
| Q4 | `qS2Back` | `GVL_IO.byBK_Out.3` | Slider 2 backward | `xMan[3]` |
| Q5 | `qFeed` | `GVL_IO.byDO16_1.0` | Feed belt (loading conveyor) | `xMan[5]` |
| Q6 | `qBeltMill` | `GVL_IO.byDO16_1.1` | Milling belt (after slider 1) | `xMan[6]` |
| Q7 | `qMill` | `GVL_IO.byDO16_1.2` | Milling motor | `xMan[7]` |
| Q8 | `qBeltDrill` | `GVL_IO.byDO16_1.3` | Drilling belt (after the miller) | `xMan[8]` |
| Q9 | `qDrill` | `GVL_IO.byDO16_1.4` | Drilling motor | `xMan[9]` |
| Q10 | `qBeltExit` | `GVL_IO.byDO16_1.5` | Exit belt | `xMan[10]` |

## 5. Program structure (PLC_PRG)

The program runs from top to bottom once per scan cycle, forever. It has six sections:

| Section | Content | May the AI change it? |
|---|---|---|
| 1. Read inputs | Copies bits from `GVL_IO` into the `b...` input variables, with polarity correction | **No** |
| 2. Timers | Detects state changes (`bRun`), watchdog enable (`bWatch`), all timer calls | Only to **add** a timer call for a new timer |
| 3. All outputs off | Sets every `q...` output to FALSE at the start of each scan | **No** |
| 4. Logic | Priority chain: manual mode → stop → watchdog → state machine (`CASE iState OF`) | **Yes**, the `CASE` part. The priority chain stays. |
| 5. Safety interlocks | Never both directions on a slider; never drive into an end button | **No** |
| 6. Write outputs | Copies the `q...` outputs into the `GVL_IO` bytes | **No** |

The device tree, PROFINET configuration, I/O mapping and `GVL_IO` are never changed by the AI.

## 6. Variables

**Commands** (written by a person online with Ctrl+F7):

| Variable | Type | Meaning |
|---|---|---|
| `bStart` | BOOL | Pulse TRUE to start. Clears itself. |
| `bStop` | BOOL | Pulse TRUE to stop or to acknowledge a fault. Clears itself. Also clears `bAuto`. |
| `bManual` | BOOL | TRUE = manual mode. Clears `bAuto`. |
| `bAuto` | BOOL, initial TRUE | TRUE = the machine starts by itself after the boot delay |
| `xMan` | ARRAY[1..10] OF BOOL | Manual output switches (see the table in section 4) |

**Sequence variables:**

| Variable | Type | Meaning |
|---|---|---|
| `iState` | INT | Current step of the state machine |
| `iPrevState` | INT | State in the previous scan, used to detect a state change |
| `iFaultState` | INT | The step that was active when the watchdog fired |
| `bRun` | BOOL | FALSE for one scan after every state change. Restarts the timers. |
| `bWatch` | BOOL | TRUE in states the watchdog covers |

**Constants** (`VAR CONSTANT`):

| Constant | Value | Meaning |
|---|---|---|
| `cInvBtn` | FALSE | Push-buttons are not inverted |
| `cInvLB` | TRUE | Light barriers are inverted (blocked = TRUE) |
| `cTimeout` | T#10S | Watchdog: maximum time for one movement step |
| `cMillTime` | T#3S | Milling duration |
| `cDrillTime` | T#3S | Drilling duration |
| `cFeedExtra` | T#500MS | Feed belt run-on after the piece has passed the slider 1 barrier |
| `cMillExit` | T#2S | Milling belt run-on after milling, to hand the piece to the drilling belt |
| `cDrillExit` | T#2S | Drilling belt run-on after drilling, to bring the piece to slider 2 |
| `cExitRun` | T#1S | Exit belt run-on after the piece reaches the exit barrier |

These are the values running on the machine.

**Timers** (all `TON`):

| Timer | Call in section 2 | Purpose |
|---|---|---|
| `tWatch` | `IN := bRun AND bWatch, PT := cTimeout` | Watchdog |
| `tMill` | `IN := bRun AND (iState = 60), PT := cMillTime` | Milling time |
| `tDrill` | `IN := bRun AND (iState = 90), PT := cDrillTime` | Drilling time |
| `tPause` | `IN := bRun AND (iState = 110), PT := cExitRun` | Exit belt run-on |
| `tLoad` | `IN := (iState = 20) AND bLB_Load, PT := T#500MS` | Piece must stay at loading for 0.5 s |
| `tBoot` | `IN := TRUE, PT := T#30S` | Boot delay before the automatic start |
| `tFeed` | `IN := bRun AND (iState = 35) AND NOT bLB_S1, PT := cFeedExtra` | Feed belt run-on |
| `tMillExit` | `IN := bRun AND (iState = 65), PT := cMillExit` | Milling belt run-on |
| `tDrillExit` | `IN := bRun AND (iState = 95), PT := cDrillExit` | Drilling belt run-on |

The watchdog covers every state except 0, 20, 60, 90 and 900:
`bWatch := (iState <> 0) AND (iState <> 20) AND (iState <> 60) AND (iState <> 90) AND (iState <> 900);`

## 7. Operating modes

Section 4 checks these in this order, so an earlier line always wins:

1. **Manual** (`bManual = TRUE`): `iState := 0`, `bAuto := FALSE`, every output follows its `xMan` switch. The safety interlocks still apply.
2. **Stop** (`bStop = TRUE`): `iState := 0`, `bStop := FALSE`, `bAuto := FALSE`. The machine stays idle until `bStart`.
3. **Watchdog** (`tWatch.Q = TRUE`): `iFaultState := iState`, `iState := 900`.
4. **Automatic**: the state machine below.

**Fault (state 900):** all outputs off. It never clears by itself. A person must pulse `bStop`, then `bStart`.

## 8. Current sequence (state machine)

| State | Name | Outputs ON in this state | Goes to | When |
|---|---|---|---|---|
| 0 | Idle | none | 10 | `bStart OR (bAuto AND tBoot.Q)`; sets `bAuto := TRUE`, `bStart := FALSE` |
| 10 | Homing | `qS1Back := NOT bS1Rear`, `qS2Back := NOT bS2Rear` | 20 | `bS1Rear AND bS2Rear` |
| 20 | Wait for piece | none | 30 | `tLoad.Q` (loading barrier blocked for 0.5 s) |
| 30 | Feed to slider 1 | `qFeed` | 35 | `bLB_S1` (piece reaches the barrier) |
| 35 | Feed run-on | `qFeed` | 40 | `tFeed.Q` (piece has passed the barrier, plus `cFeedExtra`) |
| 40 | Slider 1 forward | `qS1Fwd`, `qBeltMill` | 50 | `bS1Front` |
| 50 | Slider 1 back, belt to miller | `qS1Back := NOT bS1Rear`, `qBeltMill := NOT bLB_Mill` | 60 | `bS1Rear AND bLB_Mill` |
| 60 | Milling | `qMill` | 65 | `tMill.Q` |
| 65 | Milling belt run-on | `qBeltMill`, `qBeltDrill := NOT bLB_Drill` | 70 | `tMillExit.Q` |
| 70 | Drilling belt to drill | `qBeltDrill := NOT bLB_Drill` | 90 | `bLB_Drill` |
| 80 | (old, unused) | | | Never reached. Left over from the first version, where slider 2 was wrongly assumed to be at the drilling station. |
| 90 | Drilling | `qDrill` | 95 | `tDrill.Q` |
| 95 | Drilling belt to slider 2 | `qBeltDrill` | 96 | `tDrillExit.Q` |
| 96 | Slider 2 forward | `qS2Fwd`, `qBeltExit` | 97 | `bS2Front` |
| 97 | Slider 2 back | `qS2Back := NOT bS2Rear`, `qBeltExit` | 100 | `bS2Rear` |
| 100 | Exit belt to barrier | `qBeltExit` | 110 | `bLB_Exit` |
| 110 | Exit run-on | `qBeltExit` | 20 | `tPause.Q` (`cExitRun` after reaching the exit barrier) |
| 900 | Fault | none | 0 | Only through `bStop` (handled before the `CASE`) |
| other | | | 0 | `ELSE iState := 0` |

After state 110 the machine returns to state 20 and waits for the next piece. It runs continuously until `bStop`.

## 9. Rules the generated code must follow

**Structure**
- Change only the `CASE` part of section 4. Add a declaration or a timer call only when a new state needs it.
- Use only the variable names in this file. Declare every new variable in the top pane, with its type.
- Every state number appears once. Every state has at least one way out. No unreachable states.
- Every new timer is a `TON`, declared in the top pane, called once per scan in section 2, with `bRun AND (iState = N)` in its `IN` so it restarts on each state change.
- Every new timing value is a named constant in `VAR CONSTANT`, not a number in the code.

**Scan cycle (real-time)**
- One scan is 4 ms. The 10 s watchdog is 2500 scans, and `bRun` is FALSE for exactly one scan (4 ms) after each state change.
- No loops that wait (`WHILE`, `REPEAT`, `FOR` used for waiting). Waiting means staying in a state until a condition is TRUE.
- Outputs start each scan as FALSE (section 3). A state must switch on every output it needs, in every scan it is active.

**Safety and modes**
- A slider never gets forward and backward at the same time.
- A slider moves only toward an end button that is not yet pressed.
- Any state that moves something must reach its end condition within `cTimeout` (10 s), otherwise the watchdog fires. Run-on times must be shorter than 10 s.
- State 900 must not clear itself.
- `bStop` and `bManual` must keep clearing `bAuto`, so the machine never restarts by itself after a stop.
- Keep the boot delay (`tBoot`) on the automatic start.

**Material flow**
- Only one workpiece is in the machine at a time.
- A belt that carries a piece toward a light barrier must stop as soon as that barrier is blocked (`q... := NOT bLB_...`), in every state where it runs, so the piece does not overshoot.

## 10. Facts learned on the real machine

These were found by testing, and earlier assumptions were wrong:

- **Slider 1 sits after the end of the feed belt.** The piece must completely pass the slider 1 barrier before slider 1 pushes (state 35).
- **The milling station is in the middle of the milling belt.** After milling, the belt must keep running to hand the piece to the drilling belt (state 65).
- **Slider 2 is not at the drilling station.** It sits at the end of the drilling belt and pushes the piece onto the exit belt (states 96 and 97).
- **There is no sensor at slider 2's position.** The drilling belt runs for a fixed time (`cDrillExit`) to bring the piece there.
- **The drilling belt overshoots** if it does not stop on `bLB_Drill` in every state where it runs before drilling.
- **After a Pi reboot, PROFINET needs time to connect.** Without the 30 s boot delay, homing faulted with `iFaultState = 10`.
- **An input that never changes is usually wiring, not code.** A loose wire once sat in the loading barrier's terminal and held it at 24 V.

## 11. Open points

- **Same-scan watchdog precedence:** the watchdog is checked before the `CASE`. If the timer runs out in the same scan that the end condition becomes TRUE, the machine faults even though the step succeeded. Decide which should win.
- **State 80** is unused and could be removed.
- **Licence:** in demo mode the runtime stops after about 2 hours.
