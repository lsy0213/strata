"""Select only observed readings using monotone layer continuity."""
from decimal import Decimal
import math
import re


def consistent(pair, previous):
    depth,thickness=pair
    if previous is None or depth is None or thickness is None or thickness<=0:
        return False
    return abs(Decimal(str(depth))-Decimal(str(previous))-Decimal(str(thickness)))<=Decimal(".01")


def options(row, visual):
    baseline=tuple(row['values'])
    values=[{baseline[j]} for j in range(2)]
    for j,value in enumerate(row.get('initial',{}).get('values',[])):
        values[j].add(value)
    for group in ('retry','alternate'):
        for j,record in enumerate(row.get(group,[])):
            values[j].add(record[1])
    for pair in row.get('local_refine',[]):
        for j,record in enumerate(pair):
            values[j].add(record[1])
            # Keep an explicitly printed decimal if OCR added only nonnumeric punctuation around it.
            text=re.sub(r'\s+','',record[0]).replace('。','.')
            m=re.fullmatch(r'[^0-9.]*(\d+\.\d{1,2})[^0-9.]*',text)
            if m:
                values[j].add(float(m[1]))
    if visual:
        for j,value in enumerate(row.get('vision',{}).get('values',[])):
            values[j].add(value)
            if type(value) is int and value>=3:
                values[j].add(value/100)
    result=[]
    for a in values[0]:
        for b in values[1]:
            pair=(a,b)
            if any(v is not None and (not math.isfinite(v) or v<=0) for v in pair):
                continue
            if a is not None and b is not None and b>a:
                continue
            if row.get('supplementary') and not all(v is not None for v in pair):
                continue
            cost=sum(.18 for j,v in enumerate(pair) if v!=baseline[j])
            result.append((pair,-cost))
    if not result and not row.get('supplementary'):
        result.append((baseline,0))
    return sorted(result,key=lambda x:(-x[1],str(x[0])))


def transition(previous,pair):
    if consistent(pair,previous[0]):
        return 3
    if previous[0] is not None and pair[0] is not None:
        return .05 if pair[0]>previous[0] else -1.5
    return 0


def choose(rows, visual=False):
    states={(0,0):(0,[])}
    for row in rows:
        choices=options(row,visual)
        next_states={}
        if row.get('supplementary'):
            for pair,(quality,path) in states.items():
                next_states[pair]=(quality,path+[None])
        for pair,preference in choices:
            quality,path=max(((score+transition(prev,pair)+preference,path)
                              for prev,(score,path) in states.items()),key=lambda item:item[0])
            if row.get('supplementary'):
                quality-=1.6
            if pair not in next_states or quality>next_states[pair][0]:
                next_states[pair]=(quality,path+[pair])
        states=next_states
    return max(states.values(),key=lambda item:item[0])[1]


def dismiss_no_gap(rows, selected):
    included=[(i,pair) for i,pair in enumerate(selected) if pair is not None]
    result=list(selected)
    for i in range(1,len(included)-1):
        index,pair=included[i]
        if all(v is not None for v in pair):
            continue
        before,after=included[i-1][1],included[i+1][1]
        if before[0] is not None and consistent(after,before[0]):
            rows[index]['dismissed_reason']='前后层累深已闭合，保留为疑似误检'
            result[index]=None
    return result
