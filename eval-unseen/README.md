# Fresh unseen paraphrases for issue #11

Four synthetic runs over three new fictional families, 12 relative decisions.
These cases are not part of the supplied `KinRecall-Eval` archive. They were
written after the route rules were frozen to check how the engine and the
keyword baseline read wording the dev and challenge splits do not contain.

The labels are proposed engineering labels for software testing only. They
have not been reviewed by a clinician, and these runs say nothing about real
patient records or clinical safety.

`score.py` is a copy of the supplied `eval/score.py`, used with the split name
`dev` because the supplied scorer accepts only `dev` and `challenge`.

```sh
python3 score.py dev dev_predictions.jsonl
python3 score.py dev keyword_dev_predictions.jsonl
```
