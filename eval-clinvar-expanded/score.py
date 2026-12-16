"""Run with Python 3.9+ from the extracted folder. No packages needed."""
import json,sys
from pathlib import Path
from collections import Counter
base=Path(__file__).resolve().parent
routes={'review_discharge','reconcile_active','missing_evidence','manual_review','outside_trigger'}
def read(path):
    """Read a JSONL file into a list of row dicts."""
    return [json.loads(s) for s in Path(path).read_text(encoding='utf-8').splitlines() if s.strip()]
def index(entries):
    """Index rows by (case_id, person_id), rejecting duplicates and bad routes."""
    result={}
    for e in entries:
        k=(e['case_id'],e['person_id'])
        if k in result or e['route'] not in routes:
            raise ValueError(f'Duplicate key or invalid route for {k}')
        result[k]=e
    return result
def evaluate(split,file):
    """Score one predictions file against the answer key and print the metrics."""
    gold=index(read(base/'answers'/f'{split}.jsonl'))
    pred=index(read(file))
    if gold.keys()!=pred.keys():
        raise ValueError(f'Expected exactly one result per person. Mismatched keys: {gold.keys() ^ pred.keys()}')
    cases=read(base/'inputs'/f'{split}.jsonl')
    if {(c['case_id'],r['person_id']) for c in cases for r in c['relatives']}!=gold.keys():
        raise ValueError('Answer key does not match roster')
    errors=Counter()
    review='review_discharge'
    tp=fp=fn=invalid=0
    for c in cases:
        for r in c['relatives']:
            k=(c['case_id'],r['person_id'])
            allowed={d['doc_id'] for d in c['documents'] if d['person_id'] in (c['index_person'],k[1])}
            if not set(gold[k]['evidence']) <= allowed: raise ValueError('Bad source key')
            a,b=gold[k]['route'],pred[k]['route']
            if a!=b: errors[(a,b)]+=1
            tp+=a==b==review
            fp+=a!=review and b==review
            fn+=a==review and b!=review
            if 'evidence' in pred[k] and not set(pred[k]['evidence'])<=allowed: invalid+=1
    print(f'{split}: {len(gold)-sum(errors.values())}/{len(gold)} routes correct')
    print(f'Prior discharge: TP={tp} FP={fp} FN={fn}')
    for name,den in [('Precision',tp+fp),('Recall',tp+fn)]:
        print(name,round(tp/den,3) if den else 'undefined')
    print('Results with evidence supplied:',sum(bool(e.get('evidence')) for e in pred.values()),'Invalid source IDs or scope:',invalid)
    print('Errors (expected, predicted):',dict(errors))
if __name__=='__main__':
    if len(sys.argv)!=3 or sys.argv[1] not in ('dev','challenge'):
        sys.exit('Usage: python3 score.py dev predictions.jsonl')
    evaluate(*sys.argv[1:])
