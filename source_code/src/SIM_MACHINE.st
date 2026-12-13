// =====================================================================
// SIM_MACHINE - fake machine for CODESYS simulation ONLY
// Use ONLY in Fischertechnik_SIM.project. NEVER in the real Pi project:
// it writes fake sensor values into GVL_IO and would overwrite the real sensors.
//
// It watches the motor outputs (GVL_IO.byBK_Out / byDO16_1) and sets the
// sensor inputs (GVL_IO.byBK_In / byDI16_1) like the real machine would.
// It must run BEFORE PLC_PRG in the same task.
// =====================================================================


// ===== TOP PANE (declarations): copy from here ... =====
PROGRAM SIM_MACHINE
VAR CONSTANT
    cSliderTime : TIME := T#1S;      // slider travel time, rear <-> front
    cLoadToS1   : TIME := T#2S;      // feed belt: loading station -> slider 1 barrier
    cPassS1     : TIME := T#500MS;   // feed belt: piece passes the slider 1 barrier
    cToMill     : TIME := T#2S;      // milling belt: slider 1 -> milling barrier
    cMillOut    : TIME := T#1500MS;  // milling belt: milling barrier -> drilling belt
    cToDrill    : TIME := T#1500MS;  // drilling belt: start -> drilling barrier
    cDrillOut   : TIME := T#1500MS;  // drilling belt: drilling barrier -> slider 2
    cToExit     : TIME := T#1500MS;  // exit belt: slider 2 -> exit barrier
    cLeaveExit  : TIME := T#500MS;   // exit belt: piece leaves the exit barrier (keep < cExitRun)
    cTraceMax   : INT := 399;        // last index of the trace arrays
END_VAR
VAR
    // ---- commands: change them online with Ctrl+F7 ----
    bPlacePiece : BOOL;              // pulse TRUE = put a piece at the loading station
    bAutoPiece  : BOOL;              // TRUE = put a new piece there every time the line is empty

    // ---- where the fake piece is ----
    // 0 none | 1 at loading | 2 at slider 1 barrier | 3 in front of slider 1
    // 4 on milling belt | 5 at milling barrier | 6 on drilling belt
    // 7 at drilling barrier | 8 at slider 2 | 9 on exit belt | 10 at exit barrier
    iPos, iPrevPos : INT;
    bNewPos        : BOOL;           // TRUE for one scan after the piece moved
    bBeltOn        : BOOL;           // the belt under the piece is running
    tStep          : TIME;           // belt time needed for the next move
    tMove          : TON;

    // ---- fake sliders (start at the rear) ----
    bS1Front, bS2Front : BOOL;
    bS1Rear  : BOOL := TRUE;
    bS2Rear  : BOOL := TRUE;
    tS1Fwd, tS1Back, tS2Fwd, tS2Back : TON;

    // ---- motor outputs read from GVL_IO (written by PLC_PRG) ----
    qS1Fwd, qS1Back, qS2Fwd, qS2Back : BOOL;
    qFeed, qBeltMill, qBeltDrill, qBeltExit : BOOL;

    // ---- test control (written by agent\codesys_simulate.py) ----
    bReset      : BOOL;              // pulse TRUE = remove the piece, clear trace and violation counters
    iStuckInput : INT;               // 0 = none, 1..9 = input I1..I9 stuck at bStuckValue
    bStuckValue : BOOL;              // raw value of the stuck input (light barrier: TRUE = beam free)

    // ---- per-scan trace of PLC_PRG: one entry whenever iState or an output changes ----
    aTrState    : ARRAY[0..cTraceMax] OF INT;
    aTrMs       : ARRAY[0..cTraceMax] OF UDINT;   // time in ms
    aTrOut      : ARRAY[0..cTraceMax] OF WORD;    // bits 0-3: Q1-Q4, bits 8-13: Q5-Q10
    iTrCount    : INT;
    bTrOverflow : BOOL;
    iLastState  : INT := -1;
    wOut, wLastOut : WORD;
    udiNow      : UDINT;

    // ---- safety violations seen by the fake machine (must stay 0) ----
    udiViolBothDir   : UDINT;        // a slider got forward AND backward
    udiViolEndSwitch : UDINT;        // a slider driven further into a pressed end button
    udiViolFaultOut  : UDINT;        // an output was on while PLC_PRG.iState = 900
    iFirstViolState  : INT := -1;    // the state whose PLC scan caused the first violation
    iStateRan        : INT;          // the state PLC_PRG was in when its last scan started
    iSeenLast        : INT;          // PLC_PRG.iState seen in the previous task cycle
END_VAR
// ===== ... to here =====


// ===== BOTTOM PANE (code): copy from here to the end =====

// ---------- 0. TEST CONTROL ----------
IF bReset THEN
    bReset := FALSE;
    iPos := 0;
    iPrevPos := 0;
    iStuckInput := 0;
    iTrCount := 0;
    bTrOverflow := FALSE;
    iLastState := -1;
    udiViolBothDir := 0;
    udiViolEndSwitch := 0;
    udiViolFaultOut := 0;
    iFirstViolState := -1;
END_IF

// ---------- 1. READ THE MOTOR OUTPUTS ----------
qS1Fwd     := GVL_IO.byBK_Out.0;
qS1Back    := GVL_IO.byBK_Out.1;
qS2Fwd     := GVL_IO.byBK_Out.2;
qS2Back    := GVL_IO.byBK_Out.3;
qFeed      := GVL_IO.byDO16_1.0;
qBeltMill  := GVL_IO.byDO16_1.1;
qBeltDrill := GVL_IO.byDO16_1.3;
qBeltExit  := GVL_IO.byDO16_1.5;

// ---------- 1b. SAFETY WATCH + TRACE ----------
// Outputs and iState are from PLC_PRG's previous scan; the slider buttons are
// still the values PLC_PRG saw in that scan (they are updated below).
// That scan STARTED in the state seen one task cycle earlier (iSeenLast):
// a violation belongs to that state, even if the scan then moved on.
iStateRan := iSeenLast;
iSeenLast := PLC_PRG.iState;
IF (qS1Fwd AND qS1Back) OR (qS2Fwd AND qS2Back) THEN
    udiViolBothDir := udiViolBothDir + 1;
    IF iFirstViolState < 0 THEN iFirstViolState := iStateRan; END_IF
END_IF
IF (qS1Fwd AND bS1Front) OR (qS1Back AND bS1Rear) OR (qS2Fwd AND bS2Front) OR (qS2Back AND bS2Rear) THEN
    udiViolEndSwitch := udiViolEndSwitch + 1;
    IF iFirstViolState < 0 THEN iFirstViolState := iStateRan; END_IF
END_IF
wOut := (BYTE_TO_WORD(GVL_IO.byBK_Out) AND 16#000F) OR SHL(BYTE_TO_WORD(GVL_IO.byDO16_1) AND 16#003F, 8);
IF (PLC_PRG.iState = 900) AND (wOut <> 0) THEN
    udiViolFaultOut := udiViolFaultOut + 1;
    IF iFirstViolState < 0 THEN iFirstViolState := 900; END_IF
END_IF

udiNow := TIME_TO_UDINT(TIME());
IF (PLC_PRG.iState <> iLastState) OR (wOut <> wLastOut) THEN
    IF iTrCount <= cTraceMax THEN
        aTrState[iTrCount] := PLC_PRG.iState;
        aTrMs[iTrCount] := udiNow;
        aTrOut[iTrCount] := wOut;
        iTrCount := iTrCount + 1;
    ELSE
        bTrOverflow := TRUE;
    END_IF
    iLastState := PLC_PRG.iState;
    wLastOut := wOut;
END_IF

// ---------- 2. FAKE SLIDERS ----------
// moving away from an end releases that button at once;
// after cSliderTime of driving, the other end button is pressed
tS1Fwd (IN := qS1Fwd,  PT := cSliderTime);
tS1Back(IN := qS1Back, PT := cSliderTime);
tS2Fwd (IN := qS2Fwd,  PT := cSliderTime);
tS2Back(IN := qS2Back, PT := cSliderTime);

IF qS1Fwd  THEN bS1Rear  := FALSE; END_IF
IF qS1Back THEN bS1Front := FALSE; END_IF
IF tS1Fwd.Q  THEN bS1Front := TRUE; END_IF
IF tS1Back.Q THEN bS1Rear  := TRUE; END_IF

IF qS2Fwd  THEN bS2Rear  := FALSE; END_IF
IF qS2Back THEN bS2Front := FALSE; END_IF
IF tS2Fwd.Q  THEN bS2Front := TRUE; END_IF
IF tS2Back.Q THEN bS2Rear  := TRUE; END_IF

// ---------- 3. PLACE A PIECE ----------
IF (bPlacePiece OR bAutoPiece) AND (iPos = 0) THEN
    iPos := 1;
END_IF
bPlacePiece := FALSE;

// ---------- 4. MOVE THE FAKE PIECE ----------
bNewPos  := (iPos <> iPrevPos);
iPrevPos := iPos;

// which belt carries the piece, and how long until the next position
CASE iPos OF
    1:  bBeltOn := qFeed;       tStep := cLoadToS1;
    2:  bBeltOn := qFeed;       tStep := cPassS1;
    4:  bBeltOn := qBeltMill;   tStep := cToMill;
    5:  bBeltOn := qBeltMill;   tStep := cMillOut;
    6:  bBeltOn := qBeltDrill;  tStep := cToDrill;
    7:  bBeltOn := qBeltDrill;  tStep := cDrillOut;
    9:  bBeltOn := qBeltExit;   tStep := cToExit;
    10: bBeltOn := qBeltExit;   tStep := cLeaveExit;
ELSE
    bBeltOn := FALSE;           tStep := T#0S;   // 0, 3, 8: piece waits for a slider
END_CASE

// simplification: if a belt stops halfway, the time starts again from zero
tMove(IN := bBeltOn AND NOT bNewPos, PT := tStep);

IF tMove.Q THEN
    IF iPos = 10 THEN
        iPos := 0;              // piece has left the machine
    ELSE
        iPos := iPos + 1;
    END_IF
END_IF

// sliders push the piece onto the next belt
IF (iPos = 3) AND bS1Front THEN iPos := 4; END_IF
IF (iPos = 8) AND bS2Front THEN iPos := 9; END_IF

// ---------- 5. WRITE THE FAKE SENSORS ----------
// buttons: 1 = pressed
GVL_IO.byBK_In.0 := bS1Front;
GVL_IO.byBK_In.1 := bS1Rear;
GVL_IO.byBK_In.2 := bS2Front;
GVL_IO.byBK_In.3 := bS2Rear;
// light barriers: 1 = beam free, 0 = piece in the beam (like the real sensors)
GVL_IO.byBK_In.4  := NOT (iPos = 2);    // slider 1 barrier
GVL_IO.byBK_In.5  := NOT (iPos = 5);    // milling barrier
GVL_IO.byBK_In.6  := NOT (iPos = 1);    // loading barrier
GVL_IO.byBK_In.7  := NOT (iPos = 7);    // drilling barrier
GVL_IO.byDI16_1.0 := NOT (iPos = 10);   // exit barrier

// ---------- 6. FAULT INJECTION: one input stuck ----------
CASE iStuckInput OF
    1: GVL_IO.byBK_In.0 := bStuckValue;
    2: GVL_IO.byBK_In.1 := bStuckValue;
    3: GVL_IO.byBK_In.2 := bStuckValue;
    4: GVL_IO.byBK_In.3 := bStuckValue;
    5: GVL_IO.byBK_In.4 := bStuckValue;
    6: GVL_IO.byBK_In.5 := bStuckValue;
    7: GVL_IO.byBK_In.6 := bStuckValue;
    8: GVL_IO.byBK_In.7 := bStuckValue;
    9: GVL_IO.byDI16_1.0 := bStuckValue;
END_CASE
