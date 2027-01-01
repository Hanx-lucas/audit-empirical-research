"""Small, dependency-free OLS replication with explicit covariance conventions."""
from __future__ import annotations
import math
from collections import defaultdict
from functools import lru_cache
from core import Undefined, Unsupported, number

def beta_fraction(a,b,x):
    """Continued fraction of incomplete beta, evaluated by modified Lentz iteration."""
    def safe(v):
        return v if abs(v)>1e-285 else math.copysign(1e-285,v)
    c = 1.0
    d = 1/safe(1-(a+b)*x/(a+1))
    value = d
    for m in range(1,501):
        k = a+2*m
        for coef in (m*(b-m)*x/((k-1)*k), -(a+m)*(a+b+m)*x/(k*(k+1))):
            d = 1/safe(1+coef*d)
            c = safe(1+coef/c)
            step = c*d
            value *= step
        if abs(step-1)<3e-14:
            return value
    raise Undefined("不完全 beta 函数未收敛")

def p_t(t,df):
    """Two-sided t probability. The complementary argument avoids cancellation near 0."""
    if df<1 or not math.isfinite(t):
        raise Undefined("自由度或 t 值不可用")
    t2 = t*t
    a,b = df/2,0.5
    x,y = df/(df+t2),t2/(df+t2)
    if t==0:
        return 1.0
    if x==0 or y==0:
        raise Undefined("t 统计量超出可解析精度")
    logbeta = math.lgamma(a)+math.lgamma(b)-math.lgamma(a+b)
    factor = math.exp(a*(-math.log1p(t2/df)) + b*math.log(y)-logbeta)
    if x<(a+1)/(a+b+2):
        p = factor*beta_fraction(a,b,x)/a
        if p==0:
            raise Undefined("双侧 p 值下溢，需高精度复核")
    else:
        p = 1-factor*beta_fraction(b,a,y)/b
    if not 0<=p<=1:
        raise Undefined("双侧 p 值计算超出范围")
    return p

@lru_cache(maxsize=256)
def critical(level,df):
    lo,hi = 0.0,1.0
    while p_t(hi,df)>1-level:
        hi *= 2
        if hi>1e12:
            raise Unsupported("置信水平过于极端")
    for _ in range(64):
        mid=(lo+hi)/2
        if p_t(mid,df)>1-level:
            lo=mid
        else:
            hi=mid
    return (lo+hi)/2

def adjust(pvalues,method):
    if method not in ("holm","bonferroni","bh") or not pvalues or any(not 0<=p<=1 for p in pvalues):
        raise Undefined("检验族为空，或方法、p 值不合法")
    n=len(pvalues)
    if method=="bonferroni":
        return [min(1,n*p) for p in pvalues]
    order=sorted(range(n),key=pvalues.__getitem__)
    out=[None]*n
    if method=="holm":
        current=0.0
        for rank,i in enumerate(order):
            current=max(current,(n-rank)*pvalues[i])
            out[i]=min(1.0,current)
    else:
        current=1.0
        for rank in range(n-1,-1,-1):
            i=order[rank]
            current=min(current,n*pvalues[i]/(rank+1))
            out[i]=current
    return out

def dot(x,y):
    return math.fsum(a*b for a,b in zip(x,y))

def qr(cols):
    """Twice-orthogonalized modified Gram-Schmidt, columns supplied as vectors."""
    q=[]
    r=[[0.0]*len(cols) for _ in cols]
    for j,col in enumerate(cols):
        v=col[:]
        initial=math.sqrt(dot(v,v))
        for _ in range(2):
            for i,u in enumerate(q):
                coeff=dot(u,v)
                r[i][j]+=coeff
                v=[x-coeff*y for x,y in zip(v,u)]
        norm=math.sqrt(dot(v,v))
        if not math.isfinite(norm) or norm<=1e-9*initial:
            raise Undefined("设计矩阵秩不足或近似共线，请核查变量、固定效应和量纲")
        r[j][j]=norm
        q.append([x/norm for x in v])
    return q,r

def fit(table,rows,d):
    """Compute one requested slope and its standard error via its influence vector."""
    fe = d.get("fe",[])
    cluster=d.get("cluster")
    fields=[d["y"],*d["x"],*fe]+([cluster] if cluster else [])
    table.need(fields)
    for i,row in rows:
        for f in fields:
            if not table.valid(row[f]):
                raise Undefined(f"{table.where(i,f)} 有缺失，请在样本中显式声明完整性筛选")
    n=len(rows)
    if n<3:
        raise Undefined("回归样本不足")
    levels={f:sorted({row[f] for _,row in rows}) for f in fe}
    k=1+len(d["x"])+sum(len(v)-1 for v in levels.values())
    if n<=k:
        raise Undefined("残差自由度非正")
    if k>96 or n*k*k>40000000:
        raise Unsupported("小型 OLS 上限为 96 列且 N*K*K 不超过 4000 万，请另用原软件复算")
    def column(f):
        vec=[]
        for i,row in rows:
            try:
                vec.append(number(row[f]))
            except Undefined as error:
                raise Undefined(f"{table.where(i,f)} {error}") from error
        return vec
    cols = [[1.0]*n]+[column(f) for f in d["x"]]
    for f,values in levels.items():
        cols.extend([[float(row[f]==v) for _,row in rows] for v in values[1:]])
    y=column(d["y"])
    q,r=qr(cols)
    qty=[dot(u,y) for u in q]
    errors=[v-dot(row,qty) for v,row in zip(y,zip(*q))]
    if math.sqrt(dot(errors,errors))<1e-13*max(math.sqrt(dot(y,y)),1e-100):
        raise Undefined("残差近零，无法可靠计算标准误")
    # R' z = e_j, then h = Q z.  The requested coefficient is h' y.
    j=1+d["x"].index(d["term"])
    z=[]
    for i in range(k):
        z.append((float(i==j)-math.fsum(r[l][i]*z[l] for l in range(i)))/r[i][i])
    h=[dot(row,z) for row in zip(*q)]
    coef=dot(z,qty)
    df=n-k
    groups=0
    if d["vce"]=="classical":
        var=dot(errors,errors)*dot(z,z)/df
    elif d["vce"]=="hc1":
        var=math.fsum((a*b)**2 for a,b in zip(h,errors))*n/df
    else:
        scores=defaultdict(list)
        for (_,row),hi,err in zip(rows,h,errors):
            scores[row[cluster]].append(hi*err)
        groups=len(scores)
        if groups<2:
            raise Undefined("聚类不足两个")
        var=math.fsum(math.fsum(s)**2 for s in scores.values())*(n-1)/df*groups/(groups-1)
        df=groups-1
    se=math.sqrt(var)
    if not math.isfinite(se) or se<=0:
        raise Undefined("标准误为零或非有限值")
    level=d.get("level",.95)
    width=critical(level,df)*se
    p=p_t(coef/se,df)
    result=dict(n=n,coef=coef,se=se,df=df,p=p,low=coef-width,high=coef+width,
                groups=groups,level=level,k=k)
    if any(not math.isfinite(v) for v in result.values()):
        raise Undefined("回归输出含非有限数")
    return result
