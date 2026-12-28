"""生成七至九年级四选一开发题。运行只需 Python 3.10+ 标准库。"""
from pathlib import Path
import random,json,math,collections
root=Path(__file__).resolve().parent
bank=[]
def add(g,s,t,prompt,opts,ans,detail,tip,code,n=None):
    qid=f'J{g}-{code}'+(f'-{n:02d}' if n else '')
    rng=random.Random(qid)
    opts=list(map(str,opts))
    assert len(set(opts))==4 and str(ans) in opts and detail and tip, qid
    rng.shuffle(opts)
    bank.append(dict(id=qid,grade=g,subject=s,topic=t,kind='single',prompt=prompt,
        choices=[dict(id=str(i),text=x) for i,x in enumerate(opts)],answer=str(opts.index(str(ans))),
        explanation=detail,studyNote=tip,template=code if n else None,variant=n,
        source='original_draft',review='PENDING',published=False))

def generate(n):
    x=n+2
    def q(g,code,t,p,a,unit,reason,tip,proof,wrong):
        assert proof and a==int(a),code
        pool=[]
        for v in wrong+[a+1,a-1,a+2,a+5,a+10]:
            if v!=a and v not in pool and (not unit or v>=0):pool.append(v)
        opts=[str(i)+unit for i in [a]+pool[:3]]
        add(g,{'m':'数学','p':'物理','c':'化学'}[code[0]],t,p,opts,str(a)+unit,reason,tip,code,n)
    a=2*x+1
    q(7,'m01','绝对值',f'若 a = −{a}，那么 |a| 的值是多少？',a,'',f'−{a} 到原点的距离是 {a}，因此 |a| = {a}。','绝对值表示数轴上的点到原点的距离。',abs(-a)==a,[-a,0,a*a])
    b=3*x+7
    q(7,'m02','一元一次方程',f'解方程 3x + 7 = {b}，x 的值是多少？',x,'',f'两边减 7，得 3x = {3*x}。两边除以 3，得 x = {x}。','等式两边同时加减同一个数，等式仍成立。',3*x+7==b,[3*x,x+7,x-1])
    q(7,'m03','有理数加法',f'气温从 −{x} ℃ 上升了 {2*x+1} ℃，现在是多少？',x+1,' ℃',f'−{x} + {2*x+1} = {x+1}，现在是 {x+1} ℃。','升温用加法，初始温度的负号要保留。',x+1-(-x)==2*x+1,[x,3*x+1,2*x+1])
    q(7,'m04','线段中点',f'M 是线段 AB 的中点，AM = {x} cm。AB 的长度是多少？',2*x,' cm',f'AM = MB = {x} cm，AB = 2 × {x} = {2*x} cm。','中点把线段分成两条等长线段。',2*x-x==x,[x,x+1,3*x])
    q(7,'m05','补角',f'一个角为 {4*x+5}°，它的补角是多少？',175-4*x,'°',f'180° − {4*x+5}° = {175-4*x}°。','互补的两个角的和为 180°，互余为 90°。',175-4*x+4*x+5==180,[85-4*x,4*x+5,185-4*x])
    q(7,'m06','平面直角坐标系',f'点 P（−{x}，{x+2}）到 y 轴的距离是多少个单位长度？',x,'',f'到 y 轴的距离为横坐标的绝对值，即 |−{x}| = {x}。','到哪条坐标轴的距离，就看与该轴垂直方向的坐标。',abs(-x)==x,[x+2,2*x+2,0])
    q(8,'m07','三角形内角和',f'三角形的两个内角分别为 45° 和 {4*x+20}°，第三个内角是多少？',115-4*x,'°',f'180° − 45° − {4*x+20}° = {115-4*x}°。','三角形的内角和为 180°。',115-4*x+45+4*x+20==180,[65+4*x,135-4*x,90])
    q(8,'m08','勾股定理',f'直角三角形两条直角边分别长 {3*x} cm 和 {4*x} cm，斜边长多少？',5*x,' cm',f'斜边的平方为 {3*x}² + {4*x}² = {25*x*x}。取正平方根得 {5*x} cm。','勾股定理中，斜边是直角所对的边。',math.hypot(3*x,4*x)==5*x,[7*x,x,6*x])
    q(8,'m09','一次函数',f'已知 y = 2x − 3，当 x = {x} 时，y 的值是多少？',2*x-3,'',f'代入得 y = 2 × {x} − 3 = {2*x-3}。','把自变量的值代入函数表达式，按运算顺序计算。',(2*x-3+3)//2==x,[2*x+3,2*x,x-3])
    q(8,'m10','算术平均数',f'一组数据为 {x-1}、{x+1}、{x+3}、{x+5}，它们的平均数是多少？',x+2,'',f'四个数的和为 {4*x+8}，平均数为 {4*x+8} ÷ 4 = {x+2}。','算术平均数等于数据总和除以数据个数。',sum([x-1,x+1,x+3,x+5])==4*(x+2),[x,x+1,x+3])
    q(8,'m11','完全平方公式',f'把 (a + {x})² 展开后，含 a 的一次项系数是多少？',2*x,'',f'(a + {x})² = a² + {2*x}a + {x*x}，一次项系数是 {2*x}。','完全平方公式中间一项是两数乘积的 2 倍。',(x+1)**2-1-x*x==2*x,[x,x*x,-2*x])
    q(8,'m12','平行四边形',f'平行四边形 ABCD 的 ∠A 为 {4*x+12}°，∠B 为多少度？',168-4*x,'°',f'相邻内角互补，∠B = 180° − {4*x+12}° = {168-4*x}°。','平行四边形的对角相等，相邻内角互补。',168-4*x+4*x+12==180,[4*x+12,78-4*x,90])
    q(9,'m13','一元二次方程',f'方程 x² − {x+2}x + {2*x} = 0 的较大实数根是多少？',x,'',f'因式分解得 (x − 2)(x − {x}) = 0。两个根为 2 和 {x}，较大的是 {x}。','乘积为零，至少有一个因式为零。',x*x-(x+2)*x+2*x==0 and x>2,[2,-x,x+2])
    q(9,'m14','二次函数',f'二次函数 y = (x − {x+1})² + {x} 的最小值是多少？',x,'',f'平方项非负，当 x = {x+1} 时平方项为 0，此时最小值为 {x}。','开口向上的抛物线在顶点取得最小值。',min((j-x-1)**2+x for j in range(15))==x,[-x,x+1,0])
    q(9,'m15','反比例函数',f'已知 y = {6*x}/x，当 x = 3 时，y 的值是多少？',2*x,'',f'y = {6*x} ÷ 3 = {2*x}。','反比例函数 y = k/x 中，xy 的积为常数 k。',2*x*3==6*x,[6*x,3*x,2*x+3])
    q(9,'m16','圆周角',f'同一条劣弧所对的圆心角为 {8*x}°，这条弧所对的圆周角是多少？',4*x,'°',f'圆周角为对应圆心角的一半，即 {8*x}° ÷ 2 = {4*x}°。','应用圆周角定理时先确认两个角所对的是同一条弧。',4*x*2==8*x<180,[8*x,180-4*x,16*x])
    q(9,'m17','相似三角形',f'两个相似三角形的对应边长之比为 2∶3。较小三角形的面积为 {4*x} cm²，较大三角形的面积是多少？',9*x,' cm²',f'面积比为 4∶9，所以较大面积是 {4*x} ÷ 4 × 9 = {9*x} cm²。','相似三角形的面积比等于相似比的平方。',9*x*4==4*x*9,[6*x,8*x,12*x])
    q(9,'m18','随机事件的概率',f'袋中有 {x} 个红球和 {20-x} 个白球，除颜色外均相同。随机摸出一球，摸到红球的概率是多少？',5*x,'%',f'共有 20 个球，红球占 {x}/20 = {5*x}%。','每个结果等可能时，所求概率等于有利结果数除以总结果数。',5*x*20==100*x,[100-5*x,5*x+5,x,20])
    q(8,'p01','平均速度',f'骑行者用 20 s 通过 {20*x} m 的路段，这段路程的平均速度是多少？',x,' m/s',f'v = s/t = {20*x} ÷ 20 = {x} m/s。','平均速度用总路程除以总时间。',x*20==20*x,[2*x,20*x,x+2])
    q(8,'p02','密度',f'某金属块质量为 {(x+1)*3*x} g，体积为 {3*x} cm³。该金属的密度是多少？',x+1,' g/cm³',f'ρ = m/V = {(x+1)*3*x} ÷ {3*x} = {x+1} g/cm³。','同种均匀物质在相同条件下，密度与取样大小无关。',(x+1)*3*x==(x+1)*3*x,[3,6,27])
    q(8,'p03','重力',f'质量为 {x} kg 的物体，取 g = 10 N/kg，它受到的重力是多少？',10*x,' N',f'G = mg = {x} × 10 = {10*x} N。','质量以 kg 计，重力以 N 计。',10*x/10==x,[x,x+10,100*x])
    q(8,'p04','压强',f'物体对水平地面的压力为 {20*x} N，受力面积为 0.2 m²，压强是多少？',100*x,' Pa',f'p = F/S = {20*x} ÷ 0.2 = {100*x} Pa。','压强等于压力除以受力面积。',100*x//5==20*x,[4*x,20*x,10*x])
    q(9,'p05','欧姆定律',f'定值电阻两端电压为 {2*x} V，电流为 2 A，电阻是多少？',x,' Ω',f'R = U/I = {2*x} ÷ 2 = {x} Ω。','同一电阻两端电压和通过它的电流必须取自同一状态。',x*2==2*x,[4*x,2*x,x+2])
    q(9,'p06','电功率',f'用电器两端电压为 {x} V，工作电流为 3 A，此时电功率是多少？',3*x,' W',f'P = UI = {x} × 3 = {3*x} W。','用实际电压与实际电流的乘积计算实际功率。',3*x/3==x,[x+3,x,6*x])
    q(9,'p07','电能',f'功率为 {10*x} W 的灯持续正常工作 1 分钟，消耗多少电能？',600*x,' J',f'1 分钟 = 60 s，消耗的电能为 {10*x} × 60 = {600*x} J。','用 W 和 s 计算电能时，结果单位为 J。',600*x//60==10*x,[10*x,60*x,36000*x])
    q(9,'p08','串联电阻',f'{x} Ω 与 {x+4} Ω 的两个定值电阻串联，等效电阻为多少？',2*x+4,' Ω',f'两个电阻串联，等效电阻为 {x} + {x+4} = {2*x+4} Ω。','串联电路的总电阻等于各部分电阻之和。',2*x+4-x==x+4,[4,x+4,x*(x+4)])
    q(9,'c01','溶质质量分数',f'将 {x} g 食盐完全溶解在 {100-x} g 水中，无损失。所得溶液的溶质质量分数是多少？',x,'%',f'溶液质量为 100 g，质量分数为 {x} ÷ 100 × 100% = {x}%。','分母是溶液质量，包括溶质与溶剂。',x+100-x==100,[100-x,2*x,x+1])
    q(9,'c02','分子构成',f'{x} 个二氧化碳分子（CO₂）共含多少个氧原子？',2*x,' 个',f'每个 CO₂ 分子含 2 个氧原子，合计 {x} × 2 = {2*x} 个。','化学式中元素符号右下角的数字表示一个分子中该种原子的个数。',sum([2]*x)==2*x,[x,3*x,x+2])
    q(9,'c03','质量守恒',f'密闭容器中，{x} g 物质 A 与 {x+3} g 物质 B 恰好完全反应，只生成 C。生成 C 的质量是多少？',2*x+3,' g',f'生成物总质量等于参加反应的物质总质量，即 {x} + {x+3} = {2*x+3} g。','质量守恒计算只计入实际参加反应的物质。',2*x+3-(x+3)==x,[3,x,x+3])
    q(9,'c04','溶液稀释',f'{5*x} g 质量分数为 20% 的蔗糖溶液加水稀释至 10%，需要加水多少克？',5*x,' g',f'蔗糖质量为 {x} g，稀释后溶液质量为 {10*x} g，需要加水 {10*x} − {5*x} = {5*x} g。','加水稀释时，溶质质量保持不变。',(5*x+5*x)*10==5*x*20,[10*x,x,2*x])

for i in range(1,11):generate(i)
for row in (root/'samples.txt').read_text(encoding='utf-8-sig').splitlines():
    if not row.strip():continue
    code,g,s,t,p,right,b,c,d,detail,note=row.split('|')
    add(int(g),s,t,p,[right,b,c,d],right,detail,note,code)
bank.sort(key=lambda x:(x['grade'],x['subject'],x['id']))
assert len(set(q['prompt'] for q in bank))==len(bank)==348
assert len(set(q['id'] for q in bank))==len(bank)
def save(f,data):
    (root/f).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
save('bank.json',bank)
save('notes.json',[dict(grade=g,subject=s,topic=t,note=k,count=n) for (g,s,t,k),n in collections.Counter((q['grade'],q['subject'],q['topic'],q['studyNote']) for q in bank).items()])
if (root/'practice.tpl').exists():
    (root/'刷题预览.html').write_text((root/'practice.tpl').read_text(encoding='utf-8-sig').replace('/*BANK*/',json.dumps(bank,ensure_ascii=False).replace('</','<\\/')),encoding='utf8')
print(collections.Counter(q['grade'] for q in bank),collections.Counter(q['answer'] for q in bank))

