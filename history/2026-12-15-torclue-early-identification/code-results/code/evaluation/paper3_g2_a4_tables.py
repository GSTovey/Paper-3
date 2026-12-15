"""Render the registered failure decomposition from completed result rows."""

import argparse
from collections import defaultdict
import csv
from pathlib import Path


def mean(records,field):
    values=[float(row[field]) for row in records if row.get(field) not in (None,'')]
    return sum(values)/len(values) if values else None


def main(run):
    with (run/'failure_decomposition_audited.csv').open(encoding='utf-8',newline='') as handle:
        raw=list(csv.DictReader(handle))
    records=[row for row in raw if row['scope']=='target']
    definitions=[
        ('新承载＋新站点',lambda r:r['axis']=='carrier' and r['cohort']=='heldout_carrier_and_site'),
        ('W1 留出',lambda r:r['axis']=='load' and r['target']=='W1/default'),
        ('W2 留出',lambda r:r['axis']=='load' and r['target']=='W2/default'),
        ('W4 multi_site 留出',lambda r:r['axis']=='load' and r['target']=='W4/multi_site'),
        ('W4 ny_fixed 留出',lambda r:r['axis']=='load' and r['target']=='W4/ny_fixed')]
    fields=['original_fpr','target_only_pooled_fpr','target_only_pooled_recall','equal_fpr_recall_delta','calibration_coverage']
    output=[]
    for label,select in definitions:
        for direction in ['up','down']:
            selected=[r for r in records if select(r) and r['direction']==direction]
            if label=='新承载＋新站点':
                public={'W1/default','W2/default','W4/multi_site'}
                selected=[r for r in selected if r['target'] in public]
            row=dict(shift=label,direction=direction,model_specifications=len(selected))
            row.update({field:mean(selected,field) for field in fields})
            output.append(row)
    with (run/'failure_decomposition_table.csv').open('x',encoding='utf-8',newline='') as handle:
        writer=csv.DictWriter(handle,fieldnames=list(output[0]));writer.writeheader();writer.writerows(output)
    lines=['# RQ1 失效分解表','',
        'M0′，目标独占参考池，π=0.1%；上行／下行分别报告。原评估候选和种子配对，点值在模型规格内宏平均。',
        '池级诊断不施加承载组的 n_min 门槛，表示目标环境能够独立归池时的校准；实际部署主规则另有 n_min=100 的支持限制。','',
        '| 偏移 | 原阈值 FPR（上／下） | 池级诊断 FPR（上／下） | 等1%预算召回差（上／下，百分点） | 承载主规则支持 |',
        '|---|---:|---:|---:|---|']
    for label,_ in definitions:
        values={r['direction']:r for r in output if r['shift']==label}
        def pair(field,scale=100,signed=False):
            a,b=(values[d][field] for d in ['up','down'])
            if a is None or b is None:return 'N/A'
            return f'{a*scale:+.2f} / {b*scale:+.2f}' if signed else f'{a*scale:.2f} / {b*scale:.2f}%'
        support=('部分负载组不足' if label=='新承载＋新站点' else
                 '不足，沿用源阈值' if all(values[d]['calibration_coverage']==0 for d in values) else
                 pair('calibration_coverage'))
        lines.append(f"| {label} | {pair('original_fpr')} | {pair('target_only_pooled_fpr')} | {pair('equal_fpr_recall_delta',signed=True)} | {support} |")
    lines.extend(['',
        '等预算召回差为目标模型减已见负载检查点，在各自 FPR≤1% 的最高召回点比较；离散样本实际FPR另见审计明细。',
        'ny_fixed 的参照见过 W4，不表示该折参照检查点见过同一固定目标；变体曝光状态在明细中保留。',
        '结论覆盖本次冻结检查点和数据；不能据此推断任意训练方法均无法修复。',''])
    with (run/'failure_decomposition_table.md').open('x',encoding='utf-8') as handle:handle.write('\n'.join(lines))
    anytls=[r for r in raw if r['heldout']=='anytls' and r['scope']=='target' and r['cohort']=='heldout_carrier_and_site']
    if anytls:
        with (run/'failure_decomposition_anytls.csv').open('x',encoding='utf-8',newline='') as handle:
            writer=csv.DictWriter(handle,fieldnames=list(anytls[0]));writer.writeheader();writer.writerows(anytls)
    print('DECOMPOSITION_TABLES_COMPLETE',len(output),len(anytls),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--run',required=True,type=Path)
    main(parser.parse_args().run)
