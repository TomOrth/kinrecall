# The third unseen split

Four synthetic runs over three new fictional families, 12 relative decisions.
These cases were authored after the grouped single-model-call prompt was frozen
for issue #14, to measure the frozen systems once on wording they had not seen.
The families and paraphrases do not reuse the supplied archive, `eval-unseen/`
or `eval-unseen-2/`.

The labels are proposed engineering labels for software testing only. They
have not been reviewed by a clinician, and these runs say nothing about real
patient records or clinical safety. The set was authored by the same developer
who wrote the rules, so it is not an independently blinded evaluation.

`score.py` is a copy of the supplied `eval/score.py`, used with the split name
`dev` because the supplied scorer accepts only `dev` and `challenge`.

```sh
python3 score.py dev dev_predictions.jsonl
python3 score.py dev keyword_dev_predictions.jsonl
python3 score.py dev model_dev_predictions.jsonl
```
