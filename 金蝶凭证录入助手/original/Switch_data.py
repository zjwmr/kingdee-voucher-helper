import pandas as pd

"""注意：此脚本用于将excel数据按列转换成列表"""

df = pd.read_excel(r"D:\_MR_project\同字辈成本表\数据转换表.xlsx",
                   usecols=['订单号',"类别",'合计','订单数量'],
                   dtype=str)

order = df['订单号'].astype(str).tolist()
a = df['类别'].astype(str).tolist()
b = df['合计'].astype(str).tolist()
c = df['订单数量'].astype(str).tolist()
#d = df['加工费'].astype(str).tolist()

print(order)
print(a)
print(c)
print(b)
#print(d)

#订单号
['258106S', '258156', '268009', '268011', '268011', '268021S', '268024S', '268024S', '268027', '268029', '268029', '268037', '268038', '268041', '268042-S', '268047', '263034', '263034', 'TX25W008', 'TX26W009', 'TX25W088', 'TX26W016', 'TX26W017', 'TX26W010', 'TX26W011', 'TX26W012', 'TX26W013', 'TX26W025', 'TX26W026', 'TX26W031']

#材料

#制造费用

#工资

#加工费
