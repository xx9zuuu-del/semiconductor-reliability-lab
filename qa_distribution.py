"""R09 画布验收。仅构造独立临时库。"""
from pathlib import Path
from store import database, save, edit
from examples import ingest, sample
from distribution import save_profile


def prepare(path):
    if path.exists():
        raise ValueError('测试库必须是新文件')
    with database(path) as db:
        for batch in ('IT6H43','IWCEX8','IV6FED'):
            files=[(p.name,p.read_bytes()) for p in Path('原始数据').rglob('*'+batch+'*.csv')]
            g=ingest(db,files,task='CRG 静态',group=batch)
            db.commit()
            g=edit(db,g['id'],dict(v=g['v'],op='批次',batch=batch,status='已知',reason='独立测试'))
            db.commit()
        save_profile(db,dict(model=g['model'],brand='品牌 A',type='IGBT',voltage='650',current='75'))
        db.commit()
        # 模拟第二品牌，参数别名和单位均不同。
        name,data=sample('single',1,[('01','1490mV'),('02','1500mV'),('03','1530mV')],
                         condition='IC=75A / VG=15V',upper='2V')
        g=ingest(db,[('DEMO75-静态.csv',data.replace(b',IR',b',VCE(sat)'))],group='B01')
        g.update(batch='B01',status='已知')
        save(db,g,'批次','临时数据')
        db.commit()
        save_profile(db,dict(model=g['model'],brand='品牌 B',type='IGBT',voltage='650',current='75'))
        db.commit()


if __name__=='__main__':
    import sys
    prepare(Path(sys.argv[1]))
