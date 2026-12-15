"""Read-only checks for the TorClue comparison tables and the experimental review."""
import csv
import gzip
import math
import re
import statistics
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DIAG = ROOT / 'code-results/results/diagnostics'
EVIDENCE = DIAG / 'paper3-torclue-complementary-evidence-20261204T072942Z'
EFFICIENCY = DIAG / 'paper3-torclue-refinement-20261207T030304Z/efficiency'
LATEX = ROOT / 'paper-writing/latex'
BUDGETS = (1000, 1500, 2000, 3000, 4000, 5000, 10000)
METHODS = ('TorClue-basic', 'confidence-cascade', 'NestTor-PAST-HGB', 'ET-BERT-pooled', 'ECHO-dist-LR')
PREFIX = 'R1b-frozen'
FILES = ('internal', 'external', 'echo', 'echo-workloads', 'echo-ss')
DEFAULT = 'as-frozen'


def read(path):
    opener = gzip.open if path.suffix == '.gz' else open
    with opener(path, 'rt', encoding='utf-8', newline='') as stream:
        yield from csv.DictReader(stream)


def unique(rows, columns):
    result = {}
    for row in rows:
        key = tuple(row[k] for k in columns)
        assert key not in result, key
        result[key] = row
    return result


def check_joint():
    records = unique((x for x in read(EVIDENCE / 'internal/joint-decisions.csv.gz')
                      if x['study'] == 'site' and x['overall'] == PREFIX), ('visit_key', 'budget_ms'))
    at_two = [x for (visit, t), x in records.items() if t == '2000']
    assert len(at_two) == 994 and len(records) == 994 * len(BUDGETS)
    counts = Counter((x['local_state'], x['label'], x['overall_prediction']) for x in at_two)
    for state in ('positive', 'no_positive', 'unconfirmed'):
        print('Table IV', state, [counts[state, y, p] for y in ('1', '0') for p in ('1.0', '0.0', '')])
    earlier = [float(x['time_saved_both_correct_s']) for x in at_two
               if x['label'] == '1' and x['local_earlier_both_correct'] == 'True']
    print('Earlier correct ToP, median saving (s)', len(earlier), statistics.median(earlier))
    changed = [x for x in at_two if x['local_state'] == 'positive' and x['overall_prediction'] == '0.0']
    assert Counter(x['label'] for x in changed) == {'1': 78, '0': 15}
    for ms in (3000, 4000, 5000):
        correct = Counter()
        for x in changed:
            later = records[x['visit_key'], str(ms)]
            assert all(x[k] == later[k] for k in ('pair_key', 'label', 'fold'))
            if later['overall_prediction'] == x['label'] + '.0':
                correct[x['label']] += 1
        print(ms, 'prefix correct among the 93 changes (ToP, Pure)', correct['1'], correct['0'])


def cells(source, label):
    table = source.split(r'\label{tab:' + label + '}', 1)[1].split(r'\bottomrule', 1)[0]
    for line in table.splitlines():
        if '&' in line and (r'\multicolumn{4}' in line or re.search(r'\d+\.\d+', line)):
            line = re.sub(r'\\textbf\{([^}]+)\}', r'\1', line)
            yield [s.strip() for s in line.rstrip(' \\').split('&')]


def check_tables(rr):
    cost = {x['method']: x for x in read(EFFICIENCY / 'metrics.csv') if x['budget_ms'] == '2000'}
    workpoints = [x for x in read(EVIDENCE / 'internal/source-workpoints.csv')
                  if x['method'] == METHODS[0] and x['budget_ms'] == '2000' and x['study'] == 'site']
    for lang in ('', '-zh'):
        source = '\n'.join((LATEX / f'paper3{lang}-{part}.tex').read_text(encoding='utf-8')
                           for part in ('results', 'appendix'))
        for profile, section, offset in [(DEFAULT, 'external', 0), ('source-FPR-5%', 'calibration', 0),
                                         ('source-FPR-1%', 'calibration', 5)]:
            table = list(cells(source, section))
            assert len(table) == (5 if profile == DEFAULT else 10)
            for i, method in enumerate(METHODS):
                row = table[i + offset]
                name = ('TorClue', '置信度级联' if lang else 'Confidence Cascade', 'NestTor', 'ET-BERT', 'ECHO')[i]
                assert row[0].split('~')[0] == name
                x = rr[method, '2000', profile]
                assert int(x['n_pure']) == int(x['n_top']) == 497
                if x['feasible'] != 'True':
                    assert method == METHODS[0] and profile != DEFAULT
                    folds = [w for w in workpoints if w['profile'] == profile]
                    assert len({w['fold'] for w in folds}) == len(folds) == 5
                    cap = int(profile.split('-')[-1][:-1])
                    met = sum(int(w['early_false_positives']) <= int(w['sample_pure']) * cap // 100 for w in folds)
                    assert int(x['feasible_folds']) == met
                    assert (f'5 折中有 {met} 折' if lang else f'{met} of 5 folds') in row[1]
                    continue
                assert x['feasible_folds'] == '5'
                rates = ['tpr_full', 'fpr_full', 'balanced_correct']
                if profile == DEFAULT:
                    rates.append('balanced_pending')
                expected = [f'{100 * float(x[k]):.2f}' for k in rates] + [f"{float(x['correct_top_p50_s']):.3f}"]
                if profile == DEFAULT:
                    c = cost[method]
                    assert c['visits'] == '100'
                    speed = float(c['with_shared_tcp_replay_serial_visits_per_s'])
                    expected += [f"{float(c['with_shared_tcp_replay_ms_p50']):.3f}",
                                 f'{speed:,.0f}' if speed >= 10 else f'{speed:.1f}']
                assert row[1:] == expected, (profile, method, row, expected)
    print('Tables V and XIV match source metrics, calibration folds and timing samples in both languages.')


def main():
    data = unique((x for folder in FILES for x in read(EVIDENCE / folder / 'metrics.csv')),
                  ('study', 'source', 'target', 'method', 'budget_ms', 'profile'))
    rr = {(m, t, p): x for (s, src, dst, m, t, p), x in data.items()
          if (s, src, dst) == ('site', 'W4m-E', 'W4m')}
    check_tables(rr)
    check_joint()
    print('RR mean correct coverage (%) in Table V order, prefix only, exchanges only, added TP, added FP')
    for ms in BUDGETS:
        group = [rr[m, str(ms), DEFAULT] for m in (*METHODS, PREFIX, 'two-units-minimum')]
        print(ms, *[f"{float(x['balanced_correct'])*100:.2f}" for x in group],
              *[int(float(group[0][k]) - float(group[-2][k])) for k in ('tp', 'fp')])

    # Match every comparison by source, target and budget. Do not impute missing carrier runs.
    for study in ('site', 'workload', 'carrier'):
        for other in (*METHODS[1:], PREFIX):
            differences = []
            for (s, src, dst, m, t, p), a in data.items():
                if s != study or p != DEFAULT or m != METHODS[0] or (s == 'workload' and src == dst):
                    continue
                b = data.get((s, src, dst, other, t, p))
                if b is None:
                    assert s == 'carrier' and other == METHODS[4] and dst != 'ss'
                    continue
                assert all(a[k] == b[k] for k in ('n_top', 'n_pure', 'sites', 'folds'))
                assert a['feasible'] == b['feasible'] == 'True'
                differences.append(float(a['balanced_correct']) - float(b['balanced_correct']))
            n = len(differences)
            assert n == {'site': 7, 'workload': 42, 'carrier': 7 if other == METHODS[4] else 35}[study]
            wins = sum(d > 1e-10 for d in differences)
            ties = sum(abs(d) <= 1e-10 for d in differences)
            print(study, other, 'higher/equal/lower', wins, ties, n-wins-ties)
    for folder in FILES[:3]:
        for x in read(EVIDENCE / folder / 'contrasts.csv'):
            if (x['study'], x['budget_ms'], x['profile'], x['method']) != ('site', '2000', DEFAULT, METHODS[0]):
                continue
            m = x['reference']
            delta = float(rr[METHODS[0], '2000', DEFAULT]['balanced_correct']) - float(rr[m, '2000', DEFAULT]['balanced_correct'])
            assert math.isclose(delta, float(x['delta_balanced_correct']), abs_tol=1e-10)
            print('RR 2s paired coverage difference (pp)', m,
                  *[f"{100*float(x['delta_balanced_correct'+k]):.2f}" for k in ('', '_lo', '_hi')])


if __name__ == '__main__':
    main()
