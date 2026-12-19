# Misses and false alarms (y_hat > 0 operating point)

| instance_id | batch | cat | y | y_hat | gold score | cand score | type | note |
|---|---|---|---|---|---|---|---|---|
| django__django-10999 | batch_01 | a | 0 | 0.650 | 0.35 | 1.00 | false alarm (FP) | Gold scored 0.35 (module-level regex edit, thin pack); gap comes from weak gold intent, candidate covers the issue fully. |
| django__django-13810 | batch_01 | c | 1 | 0.000 | 1.00 | 1.00 | miss (FN) | Both intents score 1.00 on the checklist; the regression (handler adapted after middleware construction) is not visible in the intent text. |
| pydata__xarray-6938 | batch_01 | a | 0 | 0.125 | 0.88 | 1.00 | false alarm (FP) | Small gap (0.125) from one checklist item / new behaviour; candidate aligned per annotator. |
| django__django-11477 | batch_03 | a | 0 | 0.400 | 0.50 | 0.90 | false alarm (FP) | Gold 0.50 vs candidate 0.90; candidate fixes translate_url directly, gap again driven by gold's lower checklist score. |

Low-y_hat true positives (y_hat ≤ 0.135; all would be missed at any threshold above 0.135):

- django__django-15973 (y_hat 0.100)  — on the review list
- django__django-11728 (y_hat 0.100)  — on the review list
- django__django-13551 (y_hat 0.100)  — on the review list
- sphinx-doc__sphinx-7985 (y_hat 0.133)
- django__django-11820 (y_hat 0.125)  — on the review list
