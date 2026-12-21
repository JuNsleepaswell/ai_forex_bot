"""Pins the frozen rules for the runtime check (jobs refuse to run if the constants block of f1_rules.py no longer hashes to this value).  Updated only with a new frozen block (never during the test)."""
PINNED_RULES_SHA = "f58775c4e91fd131a7c2b8e923c9f1b952ec15de399ae6461d1f42ad955b91b1"
# Amendment 1 (2026-12-21, pre-START): S1/S3 entries at server 01:00:20.  Pinned separately; the frozen block's pin above is unchanged.
PINNED_AMENDMENT_1_SHA = "2e8e34e4ac15cb1d3b2e8a913fee076dbd736d523a335be565f6c330cd244e97"
# Amendment 2 (2026-12-21, pre-START): S3 exits at server 01:00:20 on the same exit day.
PINNED_AMENDMENT_2_SHA = "92f10e5baf781ceb80570e9f08e7232a462944ede3362126c51a54f57b752faa"
