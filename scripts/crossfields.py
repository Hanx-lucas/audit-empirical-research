"""Declared row identities, subset counts and point-in-time comparisons."""
from __future__ import annotations
import datetime as dt
import math
import re
from core import close, number, display, Unavailable, Undefined

DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
INSTANT = re.compile(DAY.pattern+r"T[0-9]{2}:[0-9]{2}(?::[0-9]{2}(?:\.[0-9]{1,6})?)?"
                     r"(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])")
SIGNS = {"le":"<=", "lt":"<", "sum":"=", "before":"<", "by":"<="}

def fields(d):
    return [d["left"]]+(d["parts"] if d["op"]=="sum" else [d["right"]])

def time_values(left, right):
    if DAY.fullmatch(left) and DAY.fullmatch(right):
        return dt.date.fromisoformat(left),dt.date.fromisoformat(right)
    if INSTANT.fullmatch(left) and INSTANT.fullmatch(right):
        if left.endswith("-00:00") or right.endswith("-00:00"):
            raise ValueError("unknown local offset")
        return tuple(dt.datetime.fromisoformat(t.replace("Z","+00:00")) for t in (left,right))
    raise ValueError("need two ISO dates or two timezone-aware timestamps")

def row_rules(a,table,checks):
    for d in checks:
        cols=fields(d)
        op=d["op"]
        timed=op in ("before","by")
        loc=table.path+" / checks."+d["id"]
        desc=cols[0]+" "+SIGNS[op]+" "+" + ".join(cols[1:])
        try:
            table.need(cols)
            units={table.units.get(k) for k in cols}-{None}
            if not timed and len(units)>1:
                raise Unavailable("参与逐行比较的已声明单位不一致 "+str(sorted(units)))
        except Unavailable as e:
            a.gap("data","D.ROW_INPUT",loc,e)
            continue
        bad=unknown=0
        examples,missing=[],[]
        for i,row in table.rows:
            vals=[row[k] for k in cols]
            try:
                if any(not table.valid(v) for v in vals):
                    raise Undefined("missing")
                if timed:
                    left,right=time_values(*vals)
                else:
                    left=number(vals[0])
                    right=math.fsum(number(v) for v in vals[1:])
                if op=="sum":
                    ok=close(left,right,d.get("digits",6))
                else:
                    ok=left<right if op in ("lt","before") else left<=right
            except (ArithmeticError,ValueError):
                unknown+=1
                if len(missing)<5:
                    missing.append(i)
                continue
            if not ok:
                bad+=1
                if len(examples)<5:
                    examples.append((i,display(left),display(right)))
        if not table.rows or unknown:
            msg=f"{desc}，总记录 {len(table.rows)}，缺值或无法解析 {unknown}，前 5 个记录号 {missing}。"
            if timed:
                msg+="仅比较成对 ISO 日期或有明确时区的时刻，不将日期默认为零点。"
            a.gap("data","D.ROW_INPUT",loc,Unavailable(msg))
        usable=len(table.rows)-unknown
        if not usable:
            continue
        spot=table.where(examples[0][0],cols[0]) if examples else loc
        desc+=f"，按小数 {d.get('digits',6)} 位核对" if op=="sum" else ""
        evidence=f"{desc}，可比 {usable}/{len(table.rows)}，冲突 {bad}，示例为记录号与两端值 {examples}。"
        if timed:
            evidence+="按日检查不覆盖日内顺序。"
        a.test(not bad,"data","D.ROW_TIME" if timed else "D.ROW_VALUE","P0",spot,
               ("信息时点顺序 " if timed else "逐行分母或恒等式 ")+d["id"],evidence,
               "信号可能依赖当时尚不可得的信息。" if timed else "合计可能掩盖单行的异常分母或分项错位。",
               "复核首次可得时间、数据修订、时区和执行延迟。" if timed else "对照底表逐行核对同口径数量、单位、符号和分母。",
               "信息在规定时点前可得，顺序和延迟均有记录。" if timed else "每个可比记录满足事前定义的关系，未比项已另核。",
               compared=usable,violations=bad,unknown=unknown,examples=examples)
