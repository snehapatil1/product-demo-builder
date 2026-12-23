"""Phase 5 validation on the disposable phase5_test project.

Three checks, all with real class-endpoint calls (chat + embeddings are
instrumented so the report can prove the endpoints were actually hit):

  1. Temporarily set the brief preset to social_60s, generate a script,
     report its total word count (expect ~140), then restore the preset.
  2. Inject the invented claim "Tasklane guarantees a 73% reduction in
     project costs." into one generated segment, run check_accuracy, and
     confirm that segment becomes unsupported; restore the narration and
     re-check so the script returns to a truthful state.
  3. Approve one segment (simulating the reviewer), then call
     rewrite_segment with "make it shorter": confirm only that segment
     changes, its accuracy is checked again (live endpoint call), its
     approval resets to false, and the script status becomes draft.

At the end the original brief.json and script.json are restored byte-for-byte
so the disposable project is left exactly as found.
"""
import copy
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core import llm_client, script_engine, storage  # noqa: E402
import config  # noqa: E402

PROJECT = "phase5_test"
CLAIM = "Tasklane guarantees a 73% reduction in project costs."
PROJECT_DIR = storage.project_path(PROJECT)

failures = []
results = []


def report(check: str, ok: bool, detail: str):
    results.append((check, ok, detail))
    print(f"\n[{'PASS' if ok else 'FAIL'}] {check}\n      {detail}")


def word_count(segments) -> int:
    return sum(len(str(s.get("narration") or "").split()) for s in segments)


# --------------------------------------------------------------------------
# Instrument llm_client so every endpoint call is recorded (proof of live use)
# --------------------------------------------------------------------------
_real_chat = llm_client.chat
_real_embed = llm_client.embed
CALLS = []  # each: {"kind", "url", "model", "note"}


def _classify(messages) -> str:
    text = " ".join(str(m.get("content", "")) for m in (messages or []) if isinstance(m, dict))
    if "Rewrite the narration for segment" in text:
        return "chat:segment-rewrite"
    if "Is every claim in this narration backed by the documentation excerpts?" in text:
        return "chat:accuracy-check"
    if "Write the narration for each segment below" in text:
        return "chat:script-write"
    return "chat:other"


def spy_chat(messages, json_mode=False):
    kind = _classify(messages) if isinstance(messages, list) else "chat:other"
    CALLS.append({"kind": kind, "url": config.LLM_BASE_URL,
                  "model": config.LLM_MODEL, "json_mode": json_mode})
    return _real_chat(messages, json_mode=json_mode)


def spy_embed(texts):
    CALLS.append({"kind": "embed:retrieval", "url": config.EMBED_BASE_URL,
                  "model": config.EMBED_MODEL, "json_mode": False})
    return _real_embed(texts)


llm_client.chat = spy_chat
llm_client.embed = spy_embed

# Small live probe first: proves the chat endpoint answers before anything else.
probe = llm_client.chat([{"role": "user", "content": "Reply with exactly: probe-ok"}])
print(f"[probe] LLM endpoint answered: {probe!r}")
if "probe-ok" not in str(probe):
    report("0: live endpoint probe", False,
           f"expected 'probe-ok' in reply, got {probe!r}")
    sys.exit(1)


def calls_since(idx: int) -> list:
    return [c for c in CALLS[idx:] if c["kind"].startswith("chat") or c["kind"].startswith("embed")]


# --------------------------------------------------------------------------
# Backup original files (byte-exact restore at the end)
# --------------------------------------------------------------------------
brief_bak = (PROJECT_DIR / "brief.json").read_bytes()
script_bak = (PROJECT_DIR / "script.json").read_bytes()
orig_brief = json.loads(brief_bak)
orig_script = json.loads(script_bak)


def restore_files():
    (PROJECT_DIR / "brief.json").write_bytes(brief_bak)
    (PROJECT_DIR / "script.json").write_bytes(script_bak)


try:
    # ======================================================================
    # CHECK 1: social_60s generation and word count
    # ======================================================================
    print("\n================ CHECK 1: social_60s generation ================")
    original_preset = orig_brief.get("preset")
    brief60 = dict(orig_brief)
    brief60["preset"] = "social_60s"
    storage.write_json(PROJECT, "brief", brief60)
    c1_start = len(CALLS)
    try:
        script60 = script_engine.write_script(PROJECT)
    finally:
        # Restore the preset no matter what happened above.
        storage.write_json(PROJECT, "brief", orig_brief)
    back = storage.read_json(PROJECT, "brief")
    preset_restored = back.get("preset") == original_preset
    if not preset_restored:
        report("1: restore original preset", False,
               f"brief.json preset is {back.get('preset')!r}, expected {original_preset!r}")
    else:
        report("1: restore original preset", True,
               f"brief.json preset back to {back.get('preset')!r}")

    total = word_count(script60.get("segments", []))
    segs = script60.get("segments", [])
    nsupported = sum(1 for s in segs if s.get("supported"))
    print(f"   audience={script60.get('audience')} preset={script60.get('preset')} "
          f"status={script60.get('status')}")
    for s in segs:
        print(f"   seg {s['segment_id']} (step {s['step_id']}, {s['start_s']}s-{s['end_s']}s): "
              f"{len(str(s.get('narration') or '').split())} words, supported={s.get('supported')}")
    # word budgets the engine assigned (recomputed the same way write_script does)
    budgets = script_engine._word_budget(segs, "social_60s")
    print(f"   per-segment budgets: {budgets} (sum {sum(budgets)})")
    ok1 = abs(total - 140) <= 20 and preset_restored and script60.get("preset") == "social_60s"
    report("1: social_60s total word count ~140",
           ok1,
           f"total words={total} (budget 140, per-segment {budgets}); "
           f"segments={len(segs)}, supported={nsupported}/{len(segs)}; "
           f"endpoint calls in this phase: "
           f"{[c['kind'] for c in calls_since(c1_start)]}")
    if not ok1:
        failures.append("check 1")

    # ======================================================================
    # CHECK 2: invented claim -> check_accuracy -> unsupported -> restore
    # ======================================================================
    print("\n================ CHECK 2: invented claim detection ================")
    seg2 = next((s for s in script60["segments"] if s.get("supported")), script60["segments"][0])
    seg2_id = seg2["segment_id"]
    orig_narration = seg2["narration"]
    print(f"   target: segment {seg2_id} (was supported={seg2.get('supported')})")
    seg2["narration"] = f"{orig_narration} {CLAIM}"
    storage.write_json(PROJECT, "script", script60)
    c2_start = len(CALLS)
    unsupported = script_engine.check_accuracy(PROJECT)
    c2_calls = [c["kind"] for c in calls_since(c2_start)]
    after = {s["segment_id"]: s for s in storage.read_json(PROJECT, "script")["segments"]}
    tgt = after[seg2_id]
    became_unsupported = tgt["supported"] is False and any(
        u["segment_id"] == seg2_id for u in unsupported
    )
    reason = tgt.get("support_reason", "")
    mentions_claim = "73%" in (reason + tgt["narration"]) or "cost reduction" in reason.lower() or "guarantee" in reason.lower()
    print(f"   after check: segment {seg2_id} supported={tgt['supported']}, "
          f"reason={reason!r}")
    report("2: invented claim becomes unsupported",
           became_unsupported,
           f"segment {seg2_id} supported -> {tgt['supported']}; "
           f"support_reason={reason!r}; accuracy endpoint calls={c2_calls}")
    ok2 = became_unsupported and mentions_claim and len(c2_calls) >= 1
    if not ok2:
        failures.append("check 2")

    # Restore the original narration, then re-check so the script is truthful again.
    seg2["narration"] = orig_narration
    storage.write_json(PROJECT, "script", script60)
    c2r_start = len(CALLS)
    restored_un = script_engine.check_accuracy(PROJECT)
    restored = {s["segment_id"]: s for s in storage.read_json(PROJECT, "script")["segments"]}
    rtgt = restored[seg2_id]
    report("2: narration restored and re-checked",
           rtgt["narration"] == orig_narration and rtgt["supported"] is True,
           f"segment {seg2_id} narration restored (matches original: "
           f"{rtgt['narration'] == orig_narration}), supported={rtgt['supported']}, "
           f"reason={rtgt['support_reason']!r}; re-check calls={len(CALLS) - c2r_start}")

    # ======================================================================
    # CHECK 3: approve -> rewrite_segment("make it shorter")
    # ======================================================================
    print("\n================ CHECK 3: approve + rewrite_segment ================")
    live = storage.read_json(PROJECT, "script")
    seg3_id = 1 if seg2_id != 1 else 2
    seg3 = next(s for s in live["segments"] if s["segment_id"] == seg3_id)
    before = copy.deepcopy(live)
    seg3["approved"] = True                       # reviewer approves the segment
    live["status"] = "reviewed"                    # simulated post-review state
    storage.write_json(PROJECT, "script", live)
    print(f"   pre-state: segment {seg3_id} approved=True, script status='reviewed'")

    c3_start = len(CALLS)
    rewritten = script_engine.rewrite_segment(PROJECT, seg3_id, "make it shorter")
    c3_calls = [c["kind"] for c in calls_since(c3_start)]
    after3 = storage.read_json(PROJECT, "script")

    only_target_changed = True
    diffs = []
    for b, a in zip(before["segments"], after3["segments"]):
        if b["segment_id"] == seg3_id:
            continue
        if b != a:
            only_target_changed = False
            for k in b:
                if b.get(k) != a.get(k):
                    diffs.append(f"seg {b['segment_id']}.{k}: {b.get(k)!r} -> {a.get(k)!r}")
    target_before = next(s for s in before["segments"] if s["segment_id"] == seg3_id)
    narr_changed = rewritten["narration"] != target_before["narration"]
    shorter = word_count([rewritten]) <= word_count([target_before])
    approved_reset = rewritten["approved"] is False
    status_draft = after3.get("status") == "draft"
    accuracy_rerun = any(c == "chat:accuracy-check" for c in c3_calls)
    rewrite_called = any(c == "chat:segment-rewrite" for c in c3_calls)

    print(f"   rewrite result: narration change={narr_changed} "
          f"({word_count([target_before])} -> {word_count([rewritten])} words), "
          f"approved={rewritten['approved']}, supported={rewritten['supported']}, "
          f"reason={rewritten.get('support_reason')!r}")
    print(f"   post state: status={after3.get('status')!r}")
    print(f"   endpoint calls in rewrite: {c3_calls}")
    if diffs:
        print("   OTHER SEGMENTS CHANGED:\n      " + "\n      ".join(diffs))

    ok3 = (only_target_changed and narr_changed and approved_reset and status_draft
           and accuracy_rerun and rewrite_called)
    report("3: rewrite_segment contract",
           ok3,
           f"only target changed={only_target_changed}; narration changed={narr_changed} "
           f"({word_count([target_before])}->{word_count([rewritten])} words, shorter={shorter}); "
           f"approved->{rewritten['approved']}; status->{after3.get('status')!r}; "
           f"rewrite+accuracy endpoint calls={c3_calls}")
    if not ok3:
        failures.append("check 3")

finally:
    restore_files()

# --------------------------------------------------------------------------
# Verify byte-exact restore
# --------------------------------------------------------------------------
brief_now = (PROJECT_DIR / "brief.json").read_bytes()
script_now = (PROJECT_DIR / "script.json").read_bytes()
restored_ok = (brief_now == brief_bak) and (script_now == script_bak)
report("final: disposable project restored",
       restored_ok,
       f"brief.json identical={brief_now == brief_bak}, "
       f"script.json identical={script_now == script_bak} (original fixture back in place)")

# --------------------------------------------------------------------------
# Summary
# --------------------------------------------------------------------------
print("\n================ SUMMARY ================")
print(f"endpoint traffic recorded ({len(CALLS)} calls):")
from collections import Counter
for kind, n in Counter(c["kind"] for c in CALLS).items():
    print(f"  {kind:<28} {n}")
for check, ok, detail in results:
    print(f"  {'PASS' if ok else 'FAIL'}  {check}")
print(f"\nALL CHECKS PASSED" if not failures else f"\nFAILURES: {', '.join(failures)}")
sys.exit(0 if not failures else 1)
