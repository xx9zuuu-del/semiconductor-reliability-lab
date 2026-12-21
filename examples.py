"""可复现的合成 CSV 与示例工作簿。与日常库隔离。"""
from pathlib import Path
from tempfile import TemporaryDirectory
from store import database,preview,import_group,now,edit,identifiers,get
from report import export

OUT=Path(__file__).resolve().parent/'outputs'/'R08'


def sample(tag,idx,values,condition='VR=10V',upper='≤1.50mA',lower='-'):
    lines=['DeviceID: DEMO','Date: 2026/1/%d 8:00:00'%(idx+1),'---------',
           ', -,DIE=0,'+condition,'No.,P/F,ConTest,IR',',-,-,'+upper,',-,-,'+lower,'-----------','']
    lines.extend(f'{sid},P,P,{v}' for sid,v in values)
    return (f'DEMO-{tag}-{idx}.csv','\r\n'.join(lines).encode('utf-8-sig'))


def ingest(db,files,task='合成测试',confirm=True,existing=None,group='演示组'):
    parts,errs=preview(db,files)
    assert parts and not errs,errs
    cfg=dict(task=task,group=group,model=parts[0]['info']['model'],status='原始资料未记录',
             origin='模拟数据，仅供演示',items=[dict(index=i,sha=p['sha']) for i,p in enumerate(parts)],confirm=confirm)
    if existing:cfg.update(gid=existing['id'],v=existing['v'])
    return import_group(db,parts,files,cfg)


def suite():
    yield '单次试验',[sample('single',i,[('01',x),('02',y),('03','0mA')]) for i,(x,y) in enumerate([('1.00mA','1mA'),('1200uA','1.1mA')])]
    yield '顺序模拟',[sample('sequence',i,[('01',v+'uA')]) for i,v in enumerate(('100','110','121'))]
    yield '长时间试验',[sample('HTRB',i,[('02',str(210+i*3)+'uA')]+([] if i==2 else [('01',str(100+i*4)+'uA')])) for i in range(7)]
    yield '阶梯试验',[sample('IFSM',i,[(str(k),str(100+10*i+k)+'uA') for k in ids]) for i,ids in enumerate([[1,2,3,4,5],[1,2,3,4,5],[3,4,5]])]


def configure(db,g):
    task=g['task'];nodes=g['nodes']
    for i,n in enumerate(nodes):
        if task=='长时间试验':
            n['plan']=n['hours']=[0,168,336,504,672,840,1000][i];n['label']=str(n['hours'])+' h'
        elif task=='阶梯试验':
            n.update(label=str(100+10*i)+' A',level=str(100+10*i),unit='A',events={s:'通过' for s in identifiers(n)})
            if i==1:n['events'].update({'1':'失效','2':'通过后撤样'})
            if i==2:n['events']['3']='失效'
        else:n['label']='初测' if not i else '阶段 '+str(i)
    g=edit(db,g['id'],dict(v=g['v'],op='历程',reason='模拟试验',nodes=nodes))
    db.commit()
    if task=='单次试验':
        g=edit(db,g['id'],dict(v=g['v'],op='判据',reason='仅测试',rules=[
            dict(param='IR',op='≤',pct=10,direction='增幅',version='sim1',source='合成回归用例')],accept={},ohm=False))
        db.commit()
    return g


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory() as tmp:
        with database(Path(tmp)/'isolated.sqlite') as db:
            for name,fs in suite():
                root=OUT/'脱敏样例'/name;root.mkdir(parents=True,exist_ok=True)
                for f,data in fs:(root/f).write_bytes(data)
                g=ingest(db,fs,name);db.commit()
                g=configure(db,g)
                if name!='顺序模拟':
                    (OUT/(name+'.xlsx')).write_bytes(export(g,0,len(g['nodes'])-1,'SIM-'+str(g['v']),now(),'01','full'))
                    print(name,'OK',flush=True)
            fs=[(str(p),p.read_bytes()) for p in Path('原始数据').rglob('*66048*.csv')]
            if fs:
                g=ingest(db,fs,'顺序试验',group='IQC');db.commit()
                g=edit(db,g['id'],dict(v=g['v'],op='批次',reason='文件名，测试库模拟确认同号，非正式结论',batch=g['nodes'][0]['parts'][0]['info']['batch'],status='已知'))
                (OUT/'顺序试验.xlsx').write_bytes(export(g,1,2,'TEST-'+str(g['v']),now(),'29','full'))
                print('顺序试验 OK')


if __name__=='__main__':main()
