"""Check the recovery-only directory lookup needed by Samsung's SRPMB driver."""
import hashlib
import os
import subprocess

ORIGINAL = "e2a881d40df551150e06752e47851794b7644b33a922cdb2c3bbe9974d816290"
RULE = b"allow kernel block_device:dir { search };"


def run(mode, policy):
    return subprocess.run([os.environ["T2S_POLICY_TOOL"], mode], input=policy,
                          stdout=subprocess.PIPE, check=True).stdout


def check_delta(before, after):
    if RULE in before or after.count(RULE) != 1 or after.replace(RULE + b"\n", b"") != before:
        raise ValueError("Expected exactly one stock directory search rule and no other changes")


def restore(policy):
    if hashlib.sha256(policy).hexdigest() != ORIGINAL:
        raise ValueError("Unexpected baseline recovery SELinux policy")
    updated = run("restore-search", policy)
    check_delta(run("describe", policy), run("describe", updated))
    print("Verified one stock recovery policy addition:", RULE.decode())
    return updated


def verify(policy):
    if RULE not in run("describe", policy).splitlines():
        raise ValueError("Missing Samsung kernel block directory search permission")
