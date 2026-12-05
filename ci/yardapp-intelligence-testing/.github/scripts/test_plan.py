"""Deterministic self-test of the planner (no network, no AI). Runs before every plan; a failure stops all executions."""
import plan as P

ENV = {"MAX_BUDGET_USD": "25", "MAX_TOTAL_BUDGET_USD": "100", "MAX_REPEATS": "10"}
GOOD = {"schema": "yardapp-test-config-v1", "test_id": "UT_1", "request_id": "ut-1-a", "authorised_by": "ChatGPT reviewer",
        "fully_fictional": True, "no_real_personal_or_confidential_information": True, "approved_budget_usd": 5,
        "period": {"start": "2026-06-12", "end": "2026-06-12"}}


def refused(cfg, tid="UT_1", env=ENV, repeats=1):
    try:
        P.check(cfg, tid, env, repeats)
        return False
    except P.Bad:
        return True


def t(name, cond):
    assert cond, name
    print("ok", name)


t("valid config accepted", not refused(dict(GOOD)))
for bad in ("NaN", "inf", "-1", "0", "abc", None):
    t(f"budget {bad!r} refused", refused({**GOOD, "approved_budget_usd": bad}))
t("budget above MAX_BUDGET_USD refused", refused({**GOOD, "approved_budget_usd": 26}))
t("missing MAX_BUDGET_USD refused", refused(dict(GOOD), env={}))
t("repeats need a total budget", refused(dict(GOOD), repeats=3))
t("total below per-repeat x repeats refused", refused({**GOOD, "approved_total_budget_usd": 14}, repeats=3))
t("total above MAX_TOTAL_BUDGET_USD refused", refused({**GOOD, "approved_budget_usd": 20, "approved_total_budget_usd": 200}, repeats=10))
t("valid repeats accepted", not refused({**GOOD, "approved_total_budget_usd": 15}, repeats=3))
t("too many repeats refused", refused({**GOOD, "approved_total_budget_usd": 99}, repeats=11))
for rq in ("a;rm -rf /", "../x", "$(id)", "", "a" * 65):
    t(f"request_id {rq[:12]!r} refused", refused({**GOOD, "request_id": rq}))
t("folder / test_id mismatch refused", refused(dict(GOOD), tid="OTHER"))
t("app_version traversal refused", refused({**GOOD, "app_version": "../../etc"}))
t("app_version shell refused", refused({**GOOD, "app_version": "main;id"}))
t("not fictional refused", refused({**GOOD, "fully_fictional": "yes"}))

calls = {}
P.git = lambda *a: calls.setdefault(a, "")
P.git = lambda *a: "tests/UT_1/config.json\ntests/UT_1/inputs/a.zip\n" if a[0] == "diff" else ""
t("submit branch with one test folder accepted",
  P.requested({"EVENT": "push", "GITHUB_REF_NAME": "submit/ut-1", "GITHUB_SHA": "abc"})[0] == [("UT_1", 0)])
P.git = lambda *a: "tests/UT_1/config.json\n.github/workflows/run-test.yml\n" if a[0] == "diff" else ""
try:
    P.requested({"EVENT": "push", "GITHUB_REF_NAME": "submit/x", "GITHUB_SHA": "abc"})
    t("submit branch touching other files refused", False)
except P.Bad:
    t("submit branch touching other files refused", True)
P.git = lambda *a: "tests/UT_1/config.json\ntests/UT_2/config.json\n" if a[0] == "diff" else ""
try:
    P.requested({"EVENT": "push", "GITHUB_REF_NAME": "submit/x", "GITHUB_SHA": "abc"})
    t("submit branch with two tests refused", False)
except P.Bad:
    t("submit branch with two tests refused", True)
try:
    P.requested({"EVENT": "workflow_dispatch", "INPUT_TEST": "../etc", "GITHUB_SHA": "abc"})
    t("dispatch traversal refused", False)
except P.Bad:
    t("dispatch traversal refused", True)
t("40-character commit is already immutable", P.resolve("a" * 40, {}) == "a" * 40)
print("planner self-test passed")
