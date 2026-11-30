#!/usr/bin/env python3
"""Build the 'what each GUI validation test checks' document as HTML.

Reads Validation/spec/path_definitions.json (what each path is) and the
checked-in reports under Validation/reports/paths (which stages the GUI shows
for each path) and renders one section per path plus the glossaries.
"""
import glob
import html
import json
import os
import sys

ROOT = os.path.expanduser("~/Capstone/ecen403-llm-mc-1")
DEFS = json.load(open(os.path.join(ROOT, "Validation/spec/path_definitions.json")))
REPORTS = {}
for f in sorted(glob.glob(os.path.join(ROOT, "Validation/reports/paths/*_report.json"))):
    r = json.load(open(f))
    REPORTS[r["path"]] = r
DROP = json.load(open(os.path.join(ROOT, "Validation/reports/paths/DROP_STATUS.json")))

E = html.escape

# ---------------------------------------------------------------- glossaries
CHECK_KINDS = [
    ("exact", "Reference-model comparison",
     "A predictor written from the spec (never from the RTL) takes the block's observed input "
     "transactions and predicts every output transaction. The scoreboard matches each predicted "
     "transaction against the observed one, field by field, in order. The result reads "
     "<i>matched=N/N</i>. A missing, extra or mismatched transaction fails the stage and names "
     "the field. <i>WAIVED=n field comparison(s)</i> counts comparisons skipped under an approved "
     "waiver (W-001: data on an errored CSR read; W-003: byte enables on a read), each with a "
     "written reason and a condition that retires it."),
    ("invariant", "Legality rules over the trace",
     "Used where the spec allows several correct orderings (FR-FCFS scheduling, refresh "
     "preemption), so an exact prediction would be wrong against correct RTL. A checker consumes "
     "the observed trace and reports every violation of a named rule from the spec's failure "
     "taxonomy (SCHED_001, PROTO_002, ...). The result reads <i>(N transactions, no rule "
     "broken)</i> or lists the rule and the transaction that broke it."),
    ("autonomous (shown as <i>sva</i>)", "Assertions on a block that runs by itself",
     "Nothing is driven into the block; it runs from reset (init_fsm, calibration, refresh_ctrl). "
     "The check is a set of SystemVerilog assertions generated from the spec "
     "(<i>Validation/sva/sva_rules.json</i>) and bound to the block. The row shows no separate "
     "verdict: any assertion that fires fails the path and the firing count appears in the "
     "stage that owns the block. Spacing is counted from the observed command stream, never "
     "read from the design's own counters."),
    ("conservation", "Nothing accepted is lost",
     "Six handoff rules from the interface catalog, one per edge: every <i>from</i> transaction "
     "must have produced the required number of <i>to</i> transactions by the end of the run. "
     "Host beat to request, request to enqueue, write request to data word, write command to "
     "DDR beats (host width / DDR width of them), read command to response, response to host "
     "ack. Model-free: it judges what the design never produced, which a predictor cannot see."),
    ("address_order", "Same-address requests stay in host order",
     "The scheduler may reorder across addresses but not two requests to the same word when one "
     "is a write (read-after-write, write-after-read, write-after-write). Each DRAM command is "
     "paired with the oldest unissued request of its direction and tag; an older conflicting "
     "request still waiting at that moment is a violation, and the check names the block that "
     "reordered."),
    ("host_memory", "The host reads back what it wrote",
     "Keeps the memory image the host built with its own writes and compares every read "
     "response with what the host had last written at that address <i>when the read was "
     "accepted</i>. Only bytes the host had written are compared; a read with no written byte "
     "is skipped. Sees FR-FCFS reordering, byte-mask faults and dropped data at the host port."),
    ("handshake", "Every accepted beat is acknowledged",
     "Appears only when it fails. The driver counts every beat the port accepted and every "
     "acknowledge it returned; a beat never acknowledged within its completion bound is a host "
     "access the controller lost. The conservation rows say which block lost it."),
    ("<i>block</i> (support)", "An assertion fired in a block the path does not judge",
     "A path instantiates the whole present drop so its traffic is realistic. If an assertion "
     "fires in a block that is in the simulation but not a judged stage of this path, the path "
     "still fails: the design violated the spec while this path ran."),
]

STIMULI = [
    ("random", "Seeded random host traffic with uniform addresses and idle gaps (19 requests). "
               "The baseline for the data-flow and feedback-loop paths."),
    ("wb_burst", "Wishbone linear bursts (reads and writes) and a pile of pipelined reads deeper "
                 "than the read buffer, so the burst tracker, cti/bte and the tag FIFO run at full depth."),
    ("saturate", "A long pipelined mixed stream (240 drives, no idle) that keeps every queue slot "
                 "occupied and rewritten with unlike values while the scheduler drains at its limit; "
                 "back-pressure is exercised throughout."),
    ("refresh_stress", "CSR programs a short tREFI and a small postpone budget, then sustained "
                       "writes keep the scheduler busy so refresh is postponed to the urgent threshold."),
    ("register_walk", "Writes and reads back every register in the spec's csr_register_map: RW, RO, "
                      "W1C, reserved bits and reset values."),
    ("status_poll", "Directed CSR reads of the hardware-reported status registers polled across the "
                    "boot window, so init, calibration and refresh status is judged at the register interface."),
    ("write_read", "Read-after-write pairs with no gap on the same bank: the only traffic in which "
                   "tWTR is enforced."),
    ("ack_collision", "A read to an open row, then a write beat d+1 cycles later for every d in the "
                      "spec-derived latency window, so the write's acknowledge and the read's response "
                      "are made to collide on the single wb_ack_o line."),
    ("random_v2 (constrained-random seeds)",
     "Run after the directed suite on the six traffic paths (03, 04, 07, 18, 19, 20), four seeds "
     "each by default. Still seeded and legal, but structured from the spec: row hits, row "
     "conflicts and bank switches by profile; back-pressure bursts of twice the queue depth with "
     "no idle; pacing gaps of 0 to 3 cycles so commands land near the minimum legal spacing; "
     "write-then-read and read-then-write to one address; same-address storms that fill the "
     "queue's per-entry hazard matrix. Each seed is judged by exactly the same stages as the "
     "directed path and appears in the GUI's random tally."),
]

RULES = {
    "SCHED_001": "An enqueued host request is never issued to DRAM (dropped request).",
    "SCHED_002": "A DRAM command is issued that matches no queued request or required maintenance (invented command).",
    "SCHED_003": "A pending refresh is never issued (starved by the scheduler) before the trace ends.",
    "SCHED_004": "A CAS executes against a row other than the one its request asked for.",
    "PROTO_001": "READ or WRITE issued to a bank that has no active row.",
    "PROTO_002": "ACTIVATE issued to a bank that already has an active row without an intervening PRECHARGE.",
    "REF_001": "Refresh postpone count reached cfg_max_postpone while a refresh was still owed.",
    "REF_002": "REFRESH issued while one or more banks are still active (not precharged).",
    "REF_003": "A refresh is requested before init_done.",
    "REF_004": "No refresh request is raised after init_done within the window.",
    "INIT_001": "Mode register commands issued out of the JEDEC-mandated order.",
    "INIT_002": "Insufficient delay between initialisation steps (tXPR, tZQinit, ...).",
    "INIT_003": "init_done raised before every mode register in the sequence was written.",
    "CAL_001": "Calibration reports cal_done before init_done.",
    "CAL_002": "A periodic ZQCS request is raised before cal_done.",
    "HOST_001": "Every beat the port accepts is acknowledged exactly once, within a read's worst-case service time; never an acknowledge nobody is owed.",
    "HOST_002": "Acknowledges are delivered in request order: the beat an acknowledge completes is the oldest outstanding one.",
    "TIMING_001": "READ/WRITE before tRCD after ACTIVATE to the same bank.",
    "TIMING_002": "ACTIVATE before tRP after PRECHARGE to the same bank.",
    "TIMING_003": "PRECHARGE before tRAS after ACTIVATE to the same bank.",
    "TIMING_004": "ACTIVATE before tRC after the previous ACTIVATE to the same bank.",
    "TIMING_005": "ACTIVATE to a different bank before tRRD.",
    "TIMING_006": "A fifth ACTIVATE inside the tFAW window.",
    "TIMING_007": "READ before tWTR after the last WRITE burst.",
    "TIMING_008": "PRECHARGE before tWR after the last WRITE burst.",
    "TIMING_009": "PRECHARGE before tRTP after READ.",
    "TIMING_010": "CAS to CAS (READ-READ or WRITE-WRITE) inside tCCD.",
    "TIMING_011": "Any command before tRFC after REFRESH.",
    "TIMING_012": "Average refresh interval tREFI exceeded: refreshes not issued often enough.",
    "TIMING_013": "Two MRS commands closer than tMRD (one cycle at this clock, so no assertion is generated).",
    "TIMING_014": "A non-MRS command before tMOD after an MRS command.",
    "DATA_001": "Read data returned to the host does not match the reference model.",
    "CSR_001": "Write to a read-only register or read from a write-only register.",
}

SVA_BY_BLOCK = {
    "init_fsm": ["INIT_001", "INIT_002", "INIT_003", "TIMING_013", "TIMING_014"],
    "calibration": ["CAL_001", "CAL_002"],
    "cmd_gen": ["TIMING_001", "TIMING_002", "TIMING_003", "TIMING_004", "TIMING_005", "TIMING_006",
                "TIMING_007", "TIMING_008", "TIMING_009", "TIMING_010", "TIMING_011", "TIMING_012",
                "PROTO_001", "PROTO_002"],
    "scheduler": ["REF_001", "REF_002"],
    "wb_port": ["HOST_001", "HOST_002"],
}

# What each stage row checks, keyed by the stage name the GUI shows.
STAGE_TEXT = {
    "wb_port": ("exact", "One internal request per accepted host access, in order, with the host's "
                "address, data, byte mask and direction; one write acknowledge per write; read "
                "responses returned to the host in order with the data the data path delivered. "
                "Byte enables on reads are waived (W-003)."),
    "addr_decoder": ("exact", "The 29-bit host byte address decomposes into row, column and bank "
                     "exactly as memory_geometry and the spec's address mapping say (15 row, 10 column, "
                     "3 bank bits on the golden spec), one decoded entry per request."),
    "cmd_queue+scheduler": ("invariant", "Rules " + ", ".join(
        ["SCHED_001", "SCHED_002", "SCHED_004", "PROTO_001", "PROTO_002", "REF_002"]) +
        ": every accepted request issues as a matching CAS, no CAS without a request, the CAS hits "
        "the requested row, no CAS to an idle bank, no double ACTIVATE, no REFRESH with a bank open. "
        "This stage is also where path_06 (scheduler to cmd_queue dequeue) is judged."),
    "bank_tracker+scheduler": ("invariant", "Rules PROTO_001, PROTO_002, REF_002 with the row-open "
                               "state tracked by the checker from observed ACT/PRE commands, so the "
                               "scheduler is judged against the timing permissions the bank tracker "
                               "was programmed with, not against its own bank state."),
    "scheduler": ("invariant", "Rules SCHED_003, REF_001, REF_002: every refresh request is serviced "
                  "before the trace ends, the postpone count never reaches the CSR limit while a "
                  "refresh is still owed, and no REFRESH is issued with a bank open."),
    "cmd_gen": ("exact", "Each scheduler decision becomes one DDR3 command on the pins: the logical "
                "command re-encoded to the JEDEC {CS#, RAS#, CAS#, WE#} pattern, the address bus "
                "carrying the row for ACTIVATE and the column for READ/WRITE, the bank passed "
                "through; an idle scheduler slot produces no command."),
    "data_path": ("exact", "Pack and unpack per data_path_mapping: every accepted host write word "
                  "becomes the right number of DDR beats with the right byte-mask (DM) bits; every "
                  "DDR read burst is packed into the host word the request asked for, in order."),
    "config_regs": ("exact", "Every CSR read returns what the spec's csr_register_map says: RW "
                    "registers hold what was written, RO registers reject writes, W1C bits clear "
                    "on a written one, reserved bits read as zero, reset values hold until written, "
                    "and status bits reflect the inputs the drop presents. Data on an errored read "
                    "is waived (W-001)."),
    "(conservation)": ("conservation", "The six handoff rules above over this path's trace."),
    "(address order)": ("address_order", "Same-word-address requests reach DRAM in host order when "
                        "either is a write."),
    "(host memory)": ("host_memory", "Every read response matches the host's own write image as of "
                      "the read's acceptance."),
}

AUTONOMOUS_TEXT = {
    "init_fsm": "Assertions " + ", ".join(SVA_BY_BLOCK["init_fsm"]) +
                ": MRS commands in JEDEC order, the inter-step delays (tXPR, tZQinit), init_done "
                "only after the last step (ZQCL), and tMOD after each MRS.",
    "calibration": "Assertions CAL_001, CAL_002: cal_done never before init_done, no periodic ZQCS "
                   "request before cal_done.",
    "refresh_ctrl": "Judged by the assertions bound to the blocks it drives: REF_001 and REF_002 in "
                    "the scheduler, TIMING_012 (tREFI pacing) and TIMING_011 (tRFC) at the cmd_gen "
                    "pins when those blocks are in the drop. On the status paths its pending and "
                    "starvation flags are judged through the config_regs stage.",
}

PATH_LEVEL = {
    "path_04_scheduler_bank_loop": ["PROTO_001", "PROTO_002", "REF_002"],
    "path_05_scheduler_refresh_loop": ["SCHED_003", "REF_001", "REF_002"],
    "path_08_init_to_cal": ["INIT_001", "INIT_003", "CAL_001", "CAL_002"],
    "path_09_init_to_refresh": ["REF_003", "REF_004"],
    "path_19_row_conflict": ["SCHED_001", "SCHED_002", "SCHED_004", "PROTO_001", "PROTO_002"],
    "path_20_refresh_preempt": ["REF_002", "SCHED_003", "SCHED_001"],
}

# One paragraph per path: what the test is for, in plain words.
PURPOSE = {
    "path_01_write_cmd": "A host write travels the feed-forward chain from the Wishbone port to the DDR3 "
        "command pins: port, address decoder, command queue, scheduler, command generator. Each block's "
        "output is the next block's input, so every hop is judged exactly against its own model.",
    "path_02_read_cmd": "The same chain for reads, driven as Wishbone bursts and a pile of pipelined reads "
        "deeper than the read buffer. The read responses return on this path, so the pile drains and the "
        "port's tag FIFO is exercised at full depth.",
    "path_03_read_return": "The return path: DDR read beats through the data path back to the host. The "
        "data path is judged on packing, the port on delivering each response to the right read.",
    "path_04_scheduler_bank_loop": "The feedback loop scheduler, command generator, bank tracker, "
        "scheduler. There is no single entry-to-exit prediction across a loop, so the check is legality: "
        "bank-state consistency and command legality under FR-FCFS.",
    "path_05_scheduler_refresh_loop": "The scheduler and refresh controller handshake under refresh "
        "stress: a short tREFI and small postpone budget while writes keep the scheduler busy, so "
        "refresh is postponed to the urgent threshold and must still be serviced.",
    "path_06_scheduler_dequeue": "The scheduler grant to command-queue dequeue hop. It is the same hop "
        "and the same checker as the cmd_queue+scheduler stage of path_01, so its report is derived "
        "from that run rather than simulated again.",
    "path_07_backpressure": "Back-pressure only exists while the queue is full and a request is still "
        "presented. A long pipelined stream with no idle cycles keeps every slot occupied; the port is "
        "judged exactly (every accepted request forwarded once) and conservation proves no accepted "
        "request is lost while the host is stalled.",
    "path_08_init_to_cal": "Autonomous boot: nothing is driven; the init FSM and calibration run from "
        "reset for the whole window. Ordering is judged by the path checker, inter-step timing by the "
        "init_fsm assertions.",
    "path_09_init_to_refresh": "Autonomous hand-off from initialisation to the refresh timer: no "
        "refresh may be requested before init_done, and one must be requested after it.",
    "path_10_csr_to_timing": "CSR writes broadcast the timing configuration to the bank tracker. Judged "
        "as the config_regs stage of path_12 (cfg_timing stream); report derived from that run.",
    "path_11_csr_to_refresh": "CSR writes broadcast the refresh configuration to the refresh controller. "
        "Judged as the config_regs stage of path_13 (cfg_refresh stream); report derived from that run.",
    "path_12_csr_timing_to_scheduling": "Transitive configuration: a register walk programs the timing "
        "registers, and the scheduler is then judged against the permissions the bank tracker derives "
        "from them.",
    "path_13_csr_refresh_to_scheduling": "Transitive configuration: a register walk programs the "
        "refresh registers, and the scheduler's refresh servicing is judged against them.",
    "path_14_status_init": "Init status at the register interface: the init FSM runs on its own while "
        "status reads are polled across the boot window and judged by the config_regs model.",
    "path_15_status_cal": "Calibration status at the register interface, polled across the boot window.",
    "path_16_status_refresh": "Refresh status at the register interface. With no scheduler to acknowledge, "
        "pending refreshes climb to the postpone limit and the starvation flag must surface in the CSR.",
    "path_17_full_boot": "The whole boot: init FSM and calibration autonomous, with status reads polled "
        "across the entire sequence and judged by the config_regs model.",
    "path_18_full_write": "End-to-end write and read back: read-after-write pairs with no gap on the same "
        "bank, so tWTR is enforced and the host-memory check compares what comes back with what was "
        "written. The data path is a judged stage here, so a pack or mask fault is caught on this path.",
    "path_19_row_conflict": "Row conflict resolution, PRECHARGE then ACTIVATE then CAS, across six blocks "
        "under FR-FCFS. Several orderings are legal, so the check is legality: row-hit handling, request "
        "conservation, and the timing assertions.",
    "path_20_refresh_preempt": "A transaction stream preempted by an urgent refresh: refresh stress on "
        "the full command chain, with every hop also judged exactly where the ordering is fixed.",
    "path_21_wb_port_standalone": "The Wishbone port alone, as it can be judged on a Phase-1 drop: one "
        "request per accepted host write with its address, data, mask and direction, and the write "
        "acknowledges. The request sink is tied always-ready and no read data returns, so reads are "
        "judged on the full drop by paths 02, 03, 18 and 23 instead.",
    "path_22_csr_standalone": "The CSR block alone: the register walk writes and reads back every register "
        "in the map with every status input tied to its reset value, so CTRL_STATUS must read as such. "
        "Live status bits are judged by paths 14, 15 and 16.",
    "path_23_host_ack_collision": "The HOST_001 witness: a formal counterexample reproduced in simulation. "
        "A read's response and a later write's acknowledge are made to land on the same cycle for every "
        "offset in the latency window; the port must acknowledge every beat exactly once and in order.",
}

CSS = """
@page { size: Letter; margin: 18mm 16mm 18mm 16mm; }
body { font-family: Helvetica, Arial, sans-serif; font-size: 10.2pt; color: #14213d; line-height: 1.38; }
h1 { font-size: 22pt; margin: 0 0 4px; }
h2 { font-size: 15pt; margin: 22px 0 6px; border-bottom: 2px solid #14213d; padding-bottom: 3px; page-break-after: avoid; }
h3 { font-size: 12.5pt; margin: 18px 0 4px; page-break-after: avoid; }
p { margin: 4px 0 8px; }
.sub { color: #5b6472; font-size: 9.5pt; margin-bottom: 14px; }
table { border-collapse: collapse; width: 100%; margin: 6px 0 10px; font-size: 9.3pt; page-break-inside: auto; }
th { background: #14213d; color: #f7f8f5; text-align: left; padding: 4px 6px; font-weight: 600; }
td { padding: 4px 6px; border-bottom: 1px solid #d8dbd4; vertical-align: top; }
tr { page-break-inside: avoid; }
tr:nth-child(even) td { background: #f2f4ef; }
.meta { display: grid; grid-template-columns: 110px 1fr; gap: 2px 10px; font-size: 9.4pt; margin: 4px 0 8px; }
.meta b { color: #2f6fde; font-weight: 600; }
.pass { color: #1e7a4c; font-weight: 600; }
.fail { color: #b3261e; font-weight: 600; }
.kind { font-family: Menlo, monospace; font-size: 8.8pt; white-space: nowrap; }
.rule { font-family: Menlo, monospace; font-size: 8.8pt; }
.path { page-break-inside: avoid; }
.toc td { padding: 2px 6px; border: none; }
.note { background: #eef1ec; border-left: 4px solid #2f6fde; padding: 6px 10px; margin: 8px 0 12px; }
"""


def rule_list(ids):
    return "".join(f'<tr><td class="rule">{i}</td><td>{E(RULES.get(i, ""))}</td></tr>' for i in ids)


def stage_rows(pid, rep):
    rows = []
    for st in rep.get("stages", []):
        name, kind, verdict = st.get("stage"), st.get("kind"), st.get("verdict") or ""
        summary = (st.get("summary") or "").strip()
        if kind == "autonomous":
            what = AUTONOMOUS_TEXT.get(name, "")
            shown = "sva"
            verdict_cell = "folded into the path verdict"
        elif name == "(path-level)":
            ids = PATH_LEVEL.get(pid, [])
            what = "Path checker over the whole trace, rules " + ", ".join(ids) + "."
            shown = kind
            verdict_cell = verdict
        else:
            shown, what = STAGE_TEXT.get(name, (kind, ""))
            verdict_cell = verdict
        # the figure the GUI prints in the Result column, shortened
        res = summary.split("(")[0].replace("scope=", "").strip()
        res = res.replace("strategy=", "").replace("status=", "")
        rows.append(f'<tr><td class="kind">{E(name)}</td><td class="kind">{E(shown)}</td>'
                    f'<td>{E(what)}</td>'
                    f'<td class="{ "pass" if verdict == "pass" else "fail" if verdict == "fail" else ""}">'
                    f'{E(verdict_cell)}</td></tr>')
    return "".join(rows)


def path_section(pdef):
    pid = pdef["id"]
    rep = REPORTS.get(pid, {})
    blocks = pdef.get("blocks", [])
    stim = rep.get("stimulus_generator") or pdef.get("stimulus_generator") or (
        "random" if pdef.get("stimulus_kinds") else "none (autonomous)")
    if pdef.get("mode") == "event" and not pdef.get("stimulus_generator"):
        stim = "none (autonomous)"
    window = pdef.get("window_cycles")
    settle = pdef.get("settle_cycles")
    derived = pdef.get("judged_in")
    verdict = rep.get("verdict", "")
    h = [f'<div class="path"><h3>{E(pid)}: {E(pdef["name"])}</h3>']
    h.append('<div class="meta">')
    h.append(f'<b>Category</b><span>{E(pdef.get("category", ""))}</span>')
    h.append(f'<b>Blocks judged</b><span>{E(", ".join(blocks))}</span>')
    h.append(f'<b>Strategy</b><span>{E(pdef.get("check_strategy", ""))}</span>')
    h.append(f'<b>Stimulus</b><span>{E(stim)}</span>')
    if window:
        h.append(f'<b>Window</b><span>{window:,} cycles, nothing driven</span>')
    elif settle:
        h.append(f'<b>Settle</b><span>{settle:,} cycles after the last drive, so accepted requests and their responses drain before the trace ends</span>')
    if derived:
        h.append(f'<b>Derived from</b><span>{E(derived["host"])}, stage {E(derived["stage"])}</span>')
    h.append(f'<b>Latest verdict</b><span class="{ "pass" if verdict == "pass" else "fail"}">{E(verdict.upper())} (drop {DROP["drop"]})</span>')
    h.append('</div>')
    h.append(f'<p>{E(PURPOSE.get(pid, ""))}</p>')
    if rep.get("stages"):
        h.append('<table><thead><tr><th style="width:17%">Stage</th><th style="width:11%">Check</th>'
                 '<th>What it checks</th><th style="width:9%">Verdict</th></tr></thead><tbody>')
        h.append(stage_rows(pid, rep))
        h.append('</tbody></table>')
    h.append('</div>')
    return "\n".join(h)


def main(out_html):
    paths = DEFS["paths"]
    doc = [f"<!doctype html><html><head><meta charset='utf-8'><title>Validation paths in the GUI</title>"
           f"<style>{CSS}</style></head><body>"]
    doc.append("<h1>What each validation test in the GUI checks</h1>")
    doc.append(f'<p class="sub">ECEN 404 LLM MC #1, Validation subsystem. One section per spec path as the '
               f'flow GUI lists it under Validation. Stage descriptions come from the checkers and '
               f'predictors under Validation/predictors, Validation/txn and Validation/sva; verdicts are '
               f'from the checked-in reports for drop {DROP["drop"]} '
               f'(spec {E(DROP.get("validation_spec_revision", ""))}). Generated 2026-11-17.</p>')

    doc.append("<h2>1. How to read a path in the GUI</h2>")
    doc.append("<p>Each path card shows the path name, its verdict, its strategy (exact, composed or "
               "invariant), the stimulus generator that drove it or <i>autonomous</i> when nothing was "
               "driven, and the simulated window. Under the card is a table with one row per stage: "
               "<b>Stage</b> is the block or block pair judged, or a model-free check in parentheses; "
               "<b>Check</b> is the kind of check from section 2; <b>Result</b> is the checker's own "
               "status line (matched counts, transactions seen, rules checked) and, on a failure, the "
               "first lines of detail. The Sim log, Trace and Report buttons open the raw artefacts.</p>")
    doc.append('<div class="note">A path passes only when every stage passes and no assertion fired '
               'anywhere in the simulation. Three paths (06, 10, 11) are single hops that are judged '
               'inside another path and inherit that stage\'s verdict, so the GUI shows 23 paths from '
               '20 simulations. The constrained-random seeds run after the directed suite on six of the '
               'paths and are tallied separately on the card as <i>random a/b pass</i>.</div>')

    doc.append("<h2>2. Kinds of check</h2>")
    doc.append("<table><thead><tr><th style='width:16%'>Check column</th><th style='width:20%'>Meaning</th>"
               "<th>What it does</th></tr></thead><tbody>")
    for k, m, w in CHECK_KINDS:
        doc.append(f'<tr><td class="kind">{k}</td><td>{E(m)}</td><td>{w}</td></tr>')
    doc.append("</tbody></table>")
    doc.append("<p>A path's <b>strategy</b> is how its stages are combined: <i>exact</i> is one block, one "
               "model; <i>composed</i> chains exact and invariant stages down a feed-forward path, each "
               "block's output being the next block's input; <i>invariant</i> is a feedback loop or a "
               "multi-block path where several orderings are legal, judged by legality rules and "
               "assertions instead of a prediction.</p>")

    doc.append("<h2>3. Stimulus generators</h2>")
    doc.append("<table><thead><tr><th style='width:22%'>Generator</th><th>What it drives and why</th></tr></thead><tbody>")
    for k, w in STIMULI:
        doc.append(f'<tr><td class="kind">{E(k)}</td><td>{E(w)}</td></tr>')
    doc.append("</tbody></table>")

    doc.append("<h2>4. The paths</h2>")
    doc.append("<table class='toc'><tbody>")
    for p in paths:
        v = REPORTS.get(p["id"], {}).get("verdict", "")
        doc.append(f'<tr><td class="kind">{E(p["id"])}</td><td>{E(p["name"])}</td>'
                   f'<td class="kind">{E(p.get("check_strategy", ""))}</td>'
                   f'<td class="{ "pass" if v == "pass" else "fail"}">{E(v.upper())}</td></tr>')
    doc.append("</tbody></table>")
    for p in paths:
        doc.append(path_section(p))

    doc.append("<h2>5. Rule identifiers</h2>")
    doc.append("<p>Every rule a stage names is an entry in the spec's failure taxonomy or a rule derived "
               "from it. The same identifier is what a finding carries back to the Frontend.</p>")
    doc.append("<table><thead><tr><th style='width:16%'>Rule</th><th>Violation it reports</th></tr></thead><tbody>")
    doc.append(rule_list(list(RULES)))
    doc.append("</tbody></table>")
    doc.append("<p>Assertions by block: " + "; ".join(
        f"<b>{b}</b> {', '.join(ids)}" for b, ids in SVA_BY_BLOCK.items()) +
        ". Spacing assertions are bound to cmd_gen because that is where the pins are; the rule owner "
        "the finding blames is the scheduler or the bank tracker.</p>")
    doc.append("</body></html>")
    with open(out_html, "w") as f:
        f.write("\n".join(doc))
    print("wrote", out_html, "paths", len(paths), "reports", len(REPORTS))


if __name__ == "__main__":
    main(sys.argv[1])
