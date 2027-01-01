"""Low-stakes editorial prompts. No authorship prediction or automatic rewriting."""
from __future__ import annotations
from collections import defaultdict
import re
from core import canonical

NEGATION=re.compile(r"(?:不是|并非)[^。！？\n]{1,45}(?:而是|而在于)")
EMPTY=re.compile(r"(?:以上(?:分析|结果|结论|内容)?仅供参考|(?:仍|尚)?有待(?:未来|后续)?进一步研究|"
                 r"本文难免存在(?:一些|一定的)?不足|以上结论仍需谨慎看待|这一点值得进一步关注)[。.!！]?$")
PREVIEW=re.compile(r"^(?:下文|接下来|在后文中|下一部分|下面)(?:将|会|我们将)(?:进一步|首先|依次)?"
                   r"(?:进行|介绍|说明|展开|分析|讨论|采用|检验)")
QUALIFIER=re.compile(r"置信区间|等效界|不确定|未能拒绝|未拒绝|不显著|样本外|可识别|条件于|"
                     r"外推|依赖于|无法排除|(?i:\bCI\b|confidence interval)|缺失机制|仅适用|披露")
JARGON=re.compile(r"赋能|抓手|闭环|底层逻辑|多维度|协同效应|全方位|机制链条|结构性重塑|范式转型")
NUM=re.compile(r"(?<![\w.])\d+(?:\.\d+)?(?:%|个百分点|元|倍)|\d+(?:\.\d+)?(?:%|个百分点|元|倍)")
CAUSAL=re.compile(r"(?:由此|因此|这|据此|从而)(?:可以|足以|直接)?(?:证明|证实)(?:了)?[^。]{0,35}(?:导致|因果|造成|引发)")
NULL=re.compile(r"(?:不显著|未达显著)[，, ]*(?:因此|所以|这就|就|足以)?(?:证明|表明|说明)(?:了)?"
                r"[^。；;]{0,15}(?:完全相同|没有差异|无差异|不存在差异|没有影响|无效应)")

def editorial(a,d):
    lines=a.docs[d["id"]]
    body=[]
    code=False
    references=False
    for l in lines:
        s=l.text.strip()
        if s.startswith(("\x60\x60\x60","~~~")):
            code=not code
            continue
        if re.fullmatch(r"(?i)#{0,6}\s*(参考文献|references|bibliography)\s*",s):
            references=True
        if references or code or not s or s.startswith(("#","|",">","[","- ","* ","“","「")):
            continue
        if re.match(r"^(图|表|式|公式)\s*[(（]?\d",s) or re.search(r":T\d+R\d+C\d+$|:脚注|:尾注",l.loc):
            continue
        body.append(l)
    pairs=[]
    numbers=defaultdict(list)
    def hint(l,code,title,evidence,fix):
        a.add("writing","W."+code,"review","P2",l.loc,title,evidence,
              "会分散对样本、证据或判断的注意，须结合上下文决定是否调整。",fix,
              "作者逐句确认逻辑与语气，保留科学限定、区间、引用与必要披露。")
    for l in body:
        s=l.text.strip()
        if NULL.search(s) and not re.search("不能|并不|并非|不等于|不可|不足以|未能|错误",s):
            a.add("writing","W.NULL","review","P1",l.loc,"非显著性被解释为相等",
                  "同一句出现未达显著与确定性无差异的连接。","区间仍可能包含有意义的差异。",
                  "回查估计、区间及等效界值，区分证据不足和已验证等效。","推断符合实际检验。")
        if CAUSAL.search(s) and not re.search("不能|并不|并非|不等于|不可|不足以|未能|错误",s):
            a.add("writing","W.CAUSAL","review","P1",l.loc,"核对因果动词",
                  "命中明确证明因果的措辞，未判断识别设计。","读者可能把相关误作因果。",
                  "注明识别来源、假设和反事实，核对动词强度。","论断没有超出证据范围。")
        if QUALIFIER.search(s):
            continue
        if NEGATION.search(s):
            pairs.append(l)
        if EMPTY.search(s):
            hint(l,"EMPTY","段末限定缺少具体对象","命中笼统收尾，前文可能已有具体限制。",
                 "写明哪种样本、假设或测量限制会改变哪项结论。若已交代，可删重复句。")
        if PREVIEW.search(s) and len(s)<65:
            hint(l,"PREVIEW","短段只预告下文的可能性","行首为方法预告，且行长较短。",
                 "考虑直接陈述研究问题或分析步骤，保留确有导航价值的过渡。")
        if len(JARGON.findall(s))>=3:
            hint(l,"TERMS","抽象术语集中","同一行出现至少三个候选泛词。",
                 "将术语对应到变量、操作或可检验判断，保留已定义的专业词。")
        for token in set(NUM.findall(s)):
            numbers[token].append(l)
    if len(pairs)>=2:
        hint(pairs[0],"CONTRAST","转折句式重复",f"{len(pairs)} 行出现同类对举。位置 {[l.loc for l in pairs[:5]]}。",
             "保留区分概念的必要对举，其他位置可以直接陈述结论和依据。")
    for token,seen in numbers.items():
        if len(seen)>=3:
            hint(seen[0],"REPEAT","同一读数多次解释",f"{token} 出现在 {len(seen)} 个文本单元，位置 {[l.loc for l in seen[:5]]}。",
                 "核对是否为不同分母或必要回指，合并没有新增信息的重复解释。")
    for i in range(len(body)-3):
        seq=body[i:i+4]
        sizes=[len(canonical(l.text)) for l in seq]
        if min(sizes)>=36 and max(sizes)-min(sizes)<=3 and not any(QUALIFIER.search(l.text) for l in seq):
            hint(seq[0],"RHYTHM","连续文本单元近似等长",f"至 {seq[-1].loc} 的字符数 {sizes}。换行不一定等于分段。",
                 "按论证任务决定段落长度，不要为制造差异改写有效表达。")
            break
    a.add("writing","W.SCAN","pass",None,d["path"],"候选规则扫描已执行",
          f"扫描 {len(body)} 个正文行或段。未匹配不等于语言、原创性或披露审查通过。")
